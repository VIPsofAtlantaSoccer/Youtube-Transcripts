#---------------------------------------------------------------------------------------------------------------#
# Download transcripts for a YouTube video, playlist, or channel
#
# Usage:
#   python Get_Transcripts.py "https://www.youtube.com/watch?v=...."          One video
#   python Get_Transcripts.py "https://www.youtube.com/playlist?list=...."    Playlist
#   python Get_Transcripts.py "https://www.youtube.com/@AtlantaUnited/videos" Channel
#   python Get_Transcripts.py                                                 Continue unfinished videos
#
# - Progress is saved after every video, so a stopped run can be continued
# - A new URL is processed first, then any unfinished videos from earlier runs
# - Title filters apply to playlists and channels, not to a single video
#---------------------------------------------------------------------------------------------------------------#

import argparse
import json
import re
import sys
import time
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
# Load saved progress. An unreadable file is renamed, not deleted
# Returns state dict
#---------------------------------------------------------------------------------------------------------------#
def Load_State( State_Path : Path ) -> dict[ str, Any ]:

    if ( State_Path.exists( ) ):

        try:
            State = json.loads( State_Path.read_text( encoding = "utf-8" ) )
            State[ "Videos" ].values( )
            return State

        except ( ValueError, KeyError, TypeError, AttributeError ):
            Backup_Path = State_Path.with_suffix( ".corrupt.json" )
            State_Path.replace( Backup_Path )
            print( f"[yellow]Could not read saved progress. Starting fresh. Old file: {escape( Backup_Path.name )}[/]" )

    return { "Videos": { }, "Source_Url": "", "Last_Updated": "" }


#---------------------------------------------------------------------------------------------------------------#
# Save progress. Writes a temp file first, so a crash can't damage the real one
# Returns None
#---------------------------------------------------------------------------------------------------------------#
def Save_State( State_Path : Path, State : dict[ str, Any ] ) -> None:

    State[ "Last_Updated" ] = time.strftime( "%Y-%m-%d %H:%M:%S" )

    State_Path.parent.mkdir( parents = True, exist_ok = True )
    Temp_Path = State_Path.with_suffix( ".tmp" )
    Temp_Path.write_text( json.dumps( State, indent = 2, ensure_ascii = False ), encoding = "utf-8" )
    Temp_Path.replace( State_Path )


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

        if ( Is_Single ):
            Video_Url = Source_Url
        else:
            Video_Url = Entry.get( "url" ) or f"https://www.youtube.com/watch?v={Entry[ 'id' ]}"

        Videos.append(
            {
                "Video_Id": Entry[ "id" ],
                "Title": Entry.get( "title" ) or "",
                "Video_Url": Video_Url,
                "Uploader": Entry.get( "uploader" ) or Entry.get( "channel" ) or "",
                "Upload_Date": Entry.get( "upload_date" ) or "",
            }
        )

    return Videos, Info if ( Is_Single ) else None


#---------------------------------------------------------------------------------------------------------------#
# Add videos to the saved progress, ahead of everything already there
# - Being first in the file is what makes them first in line, including after a restart
# Returns number of new videos added
#---------------------------------------------------------------------------------------------------------------#
def Add_Videos_First( State : dict[ str, Any ], Discovered : list[ dict[ str, str ] ] ) -> int:

    Existing = State[ "Videos" ]
    Videos = { }
    Added = 0

    for Video in Discovered:

        Video_Id = Video[ "Video_Id" ]

        if ( Video_Id in Existing ):
            Videos[ Video_Id ] = Existing[ Video_Id ]
            Videos[ Video_Id ].update( { "Title": Video[ "Title" ], "Video_Url": Video[ "Video_Url" ] } )
            continue

        if ( Video_Id not in Videos ):
            Added += 1

        Videos[ Video_Id ] = {
            **Video,
            "Transcript_Saved": False,
            "Status": "Queued",
            "Attempts": 0,
            "Last_Error": "",
            "Last_Attempt_Timestamp": "",
        }

    for Video_Id, Video in Existing.items( ):
        Videos.setdefault( Video_Id, Video )

    State[ "Videos" ] = Videos

    return Added


#---------------------------------------------------------------------------------------------------------------#
# Look up a URL and put its videos first in line
# - A single video is always downloaded, even if its title doesn't match or it was saved before
# Returns the lookup result if the URL is a single video, otherwise None
#---------------------------------------------------------------------------------------------------------------#
def Add_Source(
    Source_Url : str,
    State : dict[ str, Any ],
    Config : dict[ str, Any ]
) -> dict[ str, Any ] | None:

    print( f"Looking up: {escape( Source_Url )}" )

    Discovered, Single_Info = Discover_Videos( Source_Url, Config )

    if ( Single_Info is None ):
        Found = len( Discovered )
        Discovered = [ Video for Video in Discovered if ( Title_Matches( Video[ "Title" ], Config[ "filters" ] ) ) ]
        print( f"Found {Found} videos. {len( Discovered )} match the title filters." )

    Added = Add_Videos_First( State, Discovered )
    State[ "Source_Url" ] = Source_Url

    if ( Single_Info is not None ):
        for Video in Discovered:
            State[ "Videos" ][ Video[ "Video_Id" ] ][ "Transcript_Saved" ] = False

    print( f"New videos added: {Added}" )

    return Single_Info


#---------------------------------------------------------------------------------------------------------------#
# Download every unfinished video, in order, saving progress as it goes
# - A video that fails is recorded and skipped. The next run tries it again
# - If YouTube is still blocking after the last try, everything stops
# - Single_Info is the lookup result for a video that was already looked up, if any
# Returns number of videos that failed
#---------------------------------------------------------------------------------------------------------------#
def Process_Videos(
    State : dict[ str, Any ],
    State_Path : Path,
    Config : dict[ str, Any ],
    Single_Info : dict[ str, Any ] | None
) -> int:

    Queue = [ Video for Video in State[ "Videos" ].values( ) if ( not Video[ "Transcript_Saved" ] ) ]
    Sleep_Seconds = Config[ "download" ][ "sleep_between_seconds" ]
    Failed = 0

    print( f"ℹ️ {len( State[ 'Videos' ] ) - len( Queue )} already saved, {len( Queue )} remaining" )

    for Index, Video in enumerate( Queue, start = 1 ):

        if ( Index > 1 ):
            print( f"Waiting {Sleep_Seconds} seconds" )
            time.sleep( Sleep_Seconds )

        print( f"\n[bold]{Index} of {len( Queue )}: {escape( Video[ 'Title' ] )}[/]" )

        Video[ "Status" ] = "Running"
        Video[ "Attempts" ] += 1
        Video[ "Last_Error" ] = ""
        Video[ "Last_Attempt_Timestamp" ] = time.strftime( "%Y-%m-%d %H:%M:%S" )
        Save_State( State_Path, State )

        try:
            Is_Looked_Up = ( Single_Info is not None and Single_Info[ "id" ] == Video[ "Video_Id" ] )
            Output_Path = Download_Transcript( Video[ "Video_Url" ], Config, Single_Info if ( Is_Looked_Up ) else None )
            Video[ "Transcript_Saved" ] = True
            Video[ "Status" ] = "Saved"
            print( f"✅ Saved: {escape( Output_Path.name )}" )

        except ( Rate_Limit_Error, KeyboardInterrupt ) as E:
            Video[ "Status" ] = "Queued"
            Video[ "Last_Error" ] = str( E ) or "Stopped by user"
            print( f"\n❌ {escape( Video[ 'Last_Error' ] )}" )
            print( f"   Saved: {sum( V[ 'Transcript_Saved' ] for V in State[ 'Videos' ].values( ) )}", end = "" )
            print( f"   Remaining: {sum( not V[ 'Transcript_Saved' ] for V in State[ 'Videos' ].values( ) )}" )
            print( f"   Stopped at: {escape( Video[ 'Title' ] )}" )
            raise

        except Exception as E:
            Failed += 1
            Video[ "Status" ] = "Failed"
            Video[ "Last_Error" ] = str( E )
            print( f"❌ Failed: {escape( str( E ) )}" )

        finally:
            Save_State( State_Path, State )

    print( f"\n✅ Done. Saved: {len( Queue ) - Failed}   Failed: {Failed}" )

    return Failed


#---------------------------------------------------------------------------------------------------------------#
# Main
# Returns exit code: 0 = all done, 2 = error, 3 = some videos are unfinished
#---------------------------------------------------------------------------------------------------------------#
def main( ) -> int:

    Configure_Console_Encoding( )

    Parser = argparse.ArgumentParser( description = "Download transcripts for a YouTube video, playlist, or channel." )
    Parser.add_argument( "url", nargs = "?", help = "leave out to continue unfinished videos" )
    Source_Url = Parser.parse_args( ).url

    try:
        # Clears leftovers in case the last run was force-quit
        Clear_Temp( )

        Config = Load_Config( )
        State_Path = Config[ "output" ][ "state_file" ]
        State = Load_State( State_Path )
        Single_Info = None

        if ( Source_Url ):
            try:
                Single_Info = Add_Source( Source_Url, State, Config )
            except ( Rate_Limit_Error, KeyboardInterrupt ) as E:
                print( f"❌ {escape( str( E ) or 'Stopped by user' )}" )
                print( "ℹ️ The URL was not added. Run the same command again." )
                return 3

            Save_State( State_Path, State )

        Failed = Process_Videos( State, State_Path, Config, Single_Info )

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
