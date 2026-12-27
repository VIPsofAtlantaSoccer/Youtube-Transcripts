#---------------------------------------------------------------------------------------------------------------#
# Download transcripts for a YouTube video, playlist, or channel
#
# Usage:
#   python Get_Transcripts.py "https://www.youtube.com/watch?v=...."          One video
#   python Get_Transcripts.py "https://www.youtube.com/playlist?list=...."    Playlist
#   python Get_Transcripts.py "https://www.youtube.com/@AtlantaUnited/videos" Channel
#   python Get_Transcripts.py "URL" --filter                                  Only titles that match config.toml
#   python Get_Transcripts.py                                                 Continue unfinished videos
#
# - Unfinished videos are saved in a file, so a stopped run can be continued. It is deleted when none are left
# - Playlists and channels skip videos that already have a transcript in the output folder
# - A new URL is processed first, then any unfinished videos from earlier runs
# - Playlists and channels ask before downloading
# - --filter has no effect on a single video
#---------------------------------------------------------------------------------------------------------------#

import argparse
import json
import re
import sys
import time
from itertools import islice
from pathlib import Path
from typing import Any

import yt_dlp
from rich import print
from rich.markup import escape

from Config import Load_Config
from Download import Caption_Options, Clear_Temp, Download_Transcript, Rate_Limit_Error, Run_With_Retries

Continue_Message = "ℹ️ To continue, run: python Get_Transcripts.py"


#---------------------------------------------------------------------------------------------------------------#
# Use UTF-8 for console output, so emoji and accents don't crash on Windows
# Returns None
#---------------------------------------------------------------------------------------------------------------#
def Configure_Console_Encoding( ) -> None:

    for Stream in ( sys.stdout, sys.stderr ):
        if ( hasattr( Stream, "reconfigure" ) ):
            Stream.reconfigure( encoding = "utf-8", errors = "replace" )


#---------------------------------------------------------------------------------------------------------------#
# Load the unfinished videos from earlier runs. An unreadable file is renamed, not deleted
# Returns dict of video ID to video dict, in the order they will be downloaded
#---------------------------------------------------------------------------------------------------------------#
def Load_Unfinished( State_Path : Path ) -> dict[ str, dict[ str, str ] ]:

    if ( not State_Path.exists( ) ):
        return { }

    try:
        Unfinished = json.loads( State_Path.read_text( encoding = "utf-8" ) )

        if ( all( "Title" in Video and "Video_Url" in Video for Video in Unfinished.values( ) ) ):
            return Unfinished

    except ( ValueError, TypeError, AttributeError ):
        pass

    Backup_Path = State_Path.with_suffix( ".corrupt.json" )
    State_Path.replace( Backup_Path )
    print( f"[yellow]Could not read the unfinished videos. Starting fresh. Old file: {escape( Backup_Path.name )}[/]" )

    return { }


#---------------------------------------------------------------------------------------------------------------#
# Save the unfinished videos, or delete the file if there are none
# - Writes a temp file first, so a crash can't damage the real one
# Returns None
#---------------------------------------------------------------------------------------------------------------#
def Save_Unfinished( State_Path : Path, Unfinished : dict[ str, dict[ str, str ] ] ) -> None:

    if ( len( Unfinished ) == 0 ):
        State_Path.unlink( missing_ok = True )
        return

    State_Path.parent.mkdir( parents = True, exist_ok = True )
    Temp_Path = State_Path.with_suffix( ".tmp" )
    Temp_Path.write_text( json.dumps( Unfinished, indent = 2, ensure_ascii = False ), encoding = "utf-8" )
    Temp_Path.replace( State_Path )


#---------------------------------------------------------------------------------------------------------------#
# Read the video link at the top of every transcript in the output folder
# Returns all the link lines as one string
#---------------------------------------------------------------------------------------------------------------#
def Read_Saved_Links( Output_Dir : Path ) -> str:

    Links = [ ]

    for Transcript_Path in Output_Dir.glob( "*.md" ):
        with Transcript_Path.open( encoding = "utf-8", errors = "replace" ) as File:
            Links += [ Line for Line in islice( File, 10 ) if ( Line.startswith( "| Link |" ) ) ]

    return "".join( Links )


#---------------------------------------------------------------------------------------------------------------#
# Check a title against the include and exclude filters
# Returns True/False
#---------------------------------------------------------------------------------------------------------------#
def Title_Matches( Title : str, Filters : dict[ str, list[ str ] ] ) -> bool:

    def Matches_Any( Patterns : list[ str ] ) -> bool:
        return any( re.search( Pattern, Title, re.IGNORECASE ) for Pattern in Patterns )

    return Matches_Any( Filters[ "include" ] ) and not Matches_Any( Filters[ "exclude" ] )


#---------------------------------------------------------------------------------------------------------------#
# Look up the video or videos at a URL, without downloading them
# Returns ( list of video dicts, lookup result if the URL is a single video, otherwise None )
#---------------------------------------------------------------------------------------------------------------#
def Discover_Videos(
    Source_Url : str,
    Config : dict[ str, Any ]
) -> tuple[ list[ dict[ str, str ] ], dict[ str, Any ] | None ]:

    YDL_Options = { **Caption_Options( Config ), "quiet": True, "extract_flat": True }

    with yt_dlp.YoutubeDL( YDL_Options ) as YDL:

        Info = Run_With_Retries(
            lambda: YDL.extract_info( Source_Url, download = False ),
            Config[ "download" ][ "max_attempts" ],
            Config[ "download" ][ "retry_wait_seconds" ]
        )

        Is_Single = ( Info.get( "entries" ) is None )
        Entries = [ Info ] if ( Is_Single ) else list( Info[ "entries" ] )

    Videos = [ ]

    for Entry in Entries:

        if ( not Entry or not Entry.get( "id" ) ):
            continue

        # The plain link always has the video ID in it, which Read_Saved_Links relies on
        Videos.append(
            {
                "Video_Id": Entry[ "id" ],
                "Title": Entry.get( "title" ) or "",
                "Video_Url": f"https://www.youtube.com/watch?v={Entry[ 'id' ]}",
            }
        )

    return Videos, Info if ( Is_Single ) else None


#---------------------------------------------------------------------------------------------------------------#
# Ask a yes/no question. Anything but yes counts as no
# Returns True/False
#---------------------------------------------------------------------------------------------------------------#
def Ask_Yes_No( Question : str ) -> bool:

    try:
        return input( f"{Question} (y/n) " ).strip( ).lower( ) in ( "y", "yes" )
    except EOFError:
        return False


#---------------------------------------------------------------------------------------------------------------#
# Look up a URL and put its videos first in line
# - Asks first if the URL is a playlist or channel
# - A single video is always downloaded, even if it was saved before
# Returns ( new videos followed by the unfinished ones, lookup result if the URL is a single video )
# - The first is empty if there is nothing new to download, or the answer was no
#---------------------------------------------------------------------------------------------------------------#
def Add_Source(
    Source_Url : str,
    Use_Filter : bool,
    Unfinished : dict[ str, dict[ str, str ] ],
    Config : dict[ str, Any ]
) -> tuple[ dict[ str, dict[ str, str ] ], dict[ str, Any ] | None ]:

    print( f"Looking up: {escape( Source_Url )}" )

    Discovered, Single_Info = Discover_Videos( Source_Url, Config )

    if ( Single_Info is None ):

        print( f"Found {len( Discovered )} videos" )

        if ( Use_Filter ):
            Discovered = [ Video for Video in Discovered if ( Title_Matches( Video[ "Title" ], Config[ "filters" ] ) ) ]
            print( f"{len( Discovered )} match the title filters" )

        Saved_Links = Read_Saved_Links( Config[ "output" ][ "dir" ] )
        Found_Count = len( Discovered )
        Discovered = [ Video for Video in Discovered if ( Video[ "Video_Id" ] not in Saved_Links ) ]

        if ( len( Discovered ) < Found_Count ):
            print( f"{Found_Count - len( Discovered )} already saved" )

        if ( len( Discovered ) == 0 or not Ask_Yes_No( f"Download {len( Discovered )} videos?" ) ):
            print( "Nothing was added" )
            return { }, None

    New_Videos = {
        Video[ "Video_Id" ]: { "Title": Video[ "Title" ], "Video_Url": Video[ "Video_Url" ], "Last_Error": "" }
        for Video in Discovered
    }

    # Order matters: the first video in the file is the first to download, including after a restart
    Older_Videos = { Video_Id: Video for Video_Id, Video in Unfinished.items( ) if ( Video_Id not in New_Videos ) }

    return { **New_Videos, **Older_Videos }, Single_Info


#---------------------------------------------------------------------------------------------------------------#
# Download every unfinished video, in order. Each one is taken off the list once it is saved
# - A video that fails stays on the list, and the next run tries it again
# - If YouTube is still blocking after the last try, everything stops
# - Single_Info is the lookup result for a video that was already looked up, if any
# Returns number of videos that failed
#---------------------------------------------------------------------------------------------------------------#
def Process_Videos(
    Unfinished : dict[ str, dict[ str, str ] ],
    State_Path : Path,
    Config : dict[ str, Any ],
    Single_Info : dict[ str, Any ] | None
) -> int:

    Total = len( Unfinished )
    Sleep_Seconds = Config[ "download" ][ "sleep_between_seconds" ]
    Saved = 0

    print( f"ℹ️ {Total} to download" )

    for Index, ( Video_Id, Video ) in enumerate( list( Unfinished.items( ) ), start = 1 ):

        try:
            if ( Index > 1 ):
                print( f"Waiting {Sleep_Seconds} seconds" )
                time.sleep( Sleep_Seconds )

            print( f"\n[bold]{Index} of {Total}: {escape( Video[ 'Title' ] )}[/]" )

            Is_Looked_Up = ( Single_Info is not None and Single_Info[ "id" ] == Video_Id )
            Output_Path = Download_Transcript( Video[ "Video_Url" ], Config, Single_Info if ( Is_Looked_Up ) else None )

            del Unfinished[ Video_Id ]
            Saved += 1
            print( f"✅ Saved: {escape( Output_Path.name )}" )

        except ( Rate_Limit_Error, KeyboardInterrupt ) as E:
            Video[ "Last_Error" ] = str( E ) or "Stopped by user"
            print( f"\n❌ {escape( Video[ 'Last_Error' ] )}" )
            print( f"   Saved: {Saved}   Remaining: {len( Unfinished )}" )
            print( f"   Stopped at: {escape( Video[ 'Title' ] )}" )
            raise

        except Exception as E:
            Video[ "Last_Error" ] = str( E )
            print( f"❌ Failed: {escape( str( E ) )}" )

        finally:
            Save_Unfinished( State_Path, Unfinished )

    print( f"\n✅ Done. Saved: {Saved}   Failed: {Total - Saved}" )

    return Total - Saved


#---------------------------------------------------------------------------------------------------------------#
# Main
# Returns exit code: 0 = all done, 2 = error, 3 = some videos are unfinished
#---------------------------------------------------------------------------------------------------------------#
def main( ) -> int:

    Configure_Console_Encoding( )

    Parser = argparse.ArgumentParser( description = "Download transcripts for a YouTube video, playlist, or channel." )
    Parser.add_argument( "url", nargs = "?", help = "leave out to continue unfinished videos" )
    Parser.add_argument( "--filter", action = "store_true", help = "only download titles that match config.toml" )
    Arguments = Parser.parse_args( )
    Source_Url = Arguments.url

    try:
        # Clears leftovers in case the last run was force-quit
        Clear_Temp( )

        Config = Load_Config( )
        State_Path = Config[ "output" ][ "state_file" ]
        Unfinished = Load_Unfinished( State_Path )
        Single_Info = None

        if ( Source_Url ):
            try:
                Unfinished, Single_Info = Add_Source( Source_Url, Arguments.filter, Unfinished, Config )
            except ( Rate_Limit_Error, KeyboardInterrupt ) as E:
                print( f"❌ {escape( str( E ) or 'Stopped by user' )}" )
                print( "ℹ️ The URL was not added. Run the same command again." )
                return 3

            if ( len( Unfinished ) == 0 ):
                return 0

            Save_Unfinished( State_Path, Unfinished )

        Failed = Process_Videos( Unfinished, State_Path, Config, Single_Info )

        if ( Failed > 0 ):
            print( Continue_Message )
            return 3

        return 0

    except ( Rate_Limit_Error, KeyboardInterrupt ):
        print( Continue_Message )
        return 3

    except Exception as E:
        print( f"❌ {escape( str( E ) )}" )
        return 2

    finally:
        Clear_Temp( )


#---------------------------------------------------------------------------------------------------------------#
# Entry point
#---------------------------------------------------------------------------------------------------------------#
if __name__ == "__main__":
    raise SystemExit( main( ) )
