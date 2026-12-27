#---------------------------------------------------------------------------------------------------------------#
# Download the captions for one YouTube video and save them as a Markdown transcript
#
# Usage:
#   from Download import Download_Transcript, Clear_Temp
#   Output_Path = Download_Transcript( Video_Url, Config )
#---------------------------------------------------------------------------------------------------------------#

import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

import yt_dlp
from rich import print
from rich.markup import escape

from Transcript import Build_Transcript

# Not in config.toml on purpose: this folder gets deleted, so it must never point at something else
Temp_Root = Path( __file__ ).resolve( ).parent / ".temp"


#---------------------------------------------------------------------------------------------------------------#
# Raised when YouTube is still blocking requests after the last try
#---------------------------------------------------------------------------------------------------------------#
class Rate_Limit_Error( Exception ):
    pass


#---------------------------------------------------------------------------------------------------------------#
# Delete the temp folder and anything left in it
# Returns None
#---------------------------------------------------------------------------------------------------------------#
def Clear_Temp( ) -> None:

    if ( Temp_Root.exists( ) ):
        shutil.rmtree( Temp_Root )


#---------------------------------------------------------------------------------------------------------------#
# Remove characters that are not allowed in Windows filenames, and extra spaces
# Returns the cleaned string, or "Unknown" if nothing is left
#---------------------------------------------------------------------------------------------------------------#
def Clean_Text( Value : str | None ) -> str:

    Value = re.sub( r'[\\/:*?"<>|]', "", Value or "" )
    Value = re.sub( r"\s+", " ", Value ).strip( )

    return Value or "Unknown"


#---------------------------------------------------------------------------------------------------------------#
# Convert YYYYMMDD into YYYY-MM-DD
# Returns formatted string, or "0000-00-00" if unknown
#---------------------------------------------------------------------------------------------------------------#
def Format_Upload_Date( Upload_Date : str | None ) -> str:

    Match = re.fullmatch( r"(\d{4})(\d{2})(\d{2})", str( Upload_Date or "" ).strip( ) )

    if ( not Match ):
        return "0000-00-00"

    return "-".join( Match.groups( ) )


#---------------------------------------------------------------------------------------------------------------#
# Run a YouTube request, waiting and trying again if YouTube says "too many requests" (HTTP 429)
# - Waits longer after each try
# - Any other error is raised right away
# Returns whatever the request returns
#---------------------------------------------------------------------------------------------------------------#
def Run_With_Retries( Request : Callable[ [ ], Any ], Max_Attempts : int, Wait_Seconds : float ) -> Any:

    for Attempt in range( 1, Max_Attempts + 1 ):

        try:
            return Request( )

        except Exception as E:

            if ( "HTTP Error 429" not in str( E ) ):
                raise

            if ( Attempt == Max_Attempts ):
                raise Rate_Limit_Error( f"YouTube is blocking requests. Stopped after {Max_Attempts} tries." ) from E

        Wait = Wait_Seconds * Attempt
        print( f"[yellow]YouTube is blocking requests. Waiting {Wait} seconds (try {Attempt} of {Max_Attempts})[/]" )
        time.sleep( Wait )

    raise ValueError( "max_attempts must be at least 1" )


#---------------------------------------------------------------------------------------------------------------#
# Pick the caption track to download, trying languages in the order they are configured
# - First choice: captions written by the uploader, including variants such as "en-US"
# - Second choice: YouTube's automatic captions of the original audio
# - Last choice: YouTube's translation, preferably from the video's own language rather than a dub
# Returns ( language code, yt-dlp caption track )
#---------------------------------------------------------------------------------------------------------------#
def Choose_Captions( Info : dict[ str, Any ], Languages : list[ str ] ) -> tuple[ str, dict[ str, Any ] ]:

    Written = Info.get( "subtitles" ) or { }
    Automatic = Info.get( "automatic_captions" ) or { }

    for Language in Languages:

        Variants = sorted( Code for Code in Written if ( Code.startswith( f"{Language}-" ) ) )

        Choices = [ ( Code, Written.get( Code, [ ] ) ) for Code in [ Language, *Variants ] ]
        Choices += [ ( Code, Automatic.get( Code, [ ] ) ) for Code in ( f"{Language}-orig", Language ) ]

        for Code, Tracks in Choices:
            for Track in Tracks:
                # "tlang" in the link means the track is a translation
                if ( Track.get( "ext" ) == "vtt" and "tlang=" not in Track.get( "url", "" ) ):
                    return Code, Track

    for Language in Languages:

        Tracks = [
            ( Code, Track )
            for Code, Code_Tracks in Automatic.items( )
            for Track in Code_Tracks
            if ( ( Code == Language or Code.startswith( f"{Language}-" ) ) and Track.get( "ext" ) == "vtt" )
        ]

        if ( len( Tracks ) > 0 ):
            Video_Language = ( Info.get( "language" ) or "" ).split( "-" )[ 0 ]
            Is_From_Video = lambda Item: bool( re.search( rf"[?&]lang={Video_Language}\b", Item[ 1 ][ "url" ] ) )

            print( f"[yellow]No original captions for: {Language}. Using YouTube's translation[/]" )
            return next( filter( Is_From_Video, Tracks ), Tracks[ 0 ] ) if ( Video_Language ) else Tracks[ 0 ]

    raise RuntimeError( f"No captions found for: {', '.join( Languages )}" )


#---------------------------------------------------------------------------------------------------------------#
# Caption settings for yt-dlp. Every video lookup must use these, or the result has no caption links
# Returns dict of yt-dlp options
#---------------------------------------------------------------------------------------------------------------#
def Caption_Options( Config : dict[ str, Any ] ) -> dict[ str, Any ]:

    return {
        "skip_download": True,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": Config[ "youtube" ][ "subtitle_languages" ],
        "subtitlesformat": "vtt",
        "noprogress": True,
    }


#---------------------------------------------------------------------------------------------------------------#
# Download one video's captions, clean them up, and save them as YYYY-MM-DD - Uploader - Title.md
# - Pass Info if the video was already looked up, so YouTube isn't asked twice
# - The video's temp folder is always deleted, even after an error or Ctrl+C
# Returns the output path
#---------------------------------------------------------------------------------------------------------------#
def Download_Transcript(
    Video_Url : str,
    Config : dict[ str, Any ],
    Info : dict[ str, Any ] | None = None
) -> Path:

    Languages = Config[ "youtube" ][ "subtitle_languages" ]
    Max_Attempts = Config[ "download" ][ "max_attempts" ]
    Wait_Seconds = Config[ "download" ][ "retry_wait_seconds" ]
    Output_Dir = Config[ "output" ][ "dir" ]

    Temp_Root.mkdir( exist_ok = True )

    with tempfile.TemporaryDirectory( dir = Temp_Root ) as Temp_Name:

        Temp_Dir = Path( Temp_Name )

        YDL_Options = { **Caption_Options( Config ), "outtmpl": str( Temp_Dir / "captions.%(ext)s" ) }

        with yt_dlp.YoutubeDL( YDL_Options ) as YDL:

            if ( Info is None ):
                Info = Run_With_Retries(
                    lambda: YDL.extract_info( Video_Url, download = False ), Max_Attempts, Wait_Seconds
                )

            Code, Track = Choose_Captions( Info, Languages )
            Info[ "requested_subtitles" ] = { Code: Track }

            Run_With_Retries( lambda: YDL.process_info( Info ), Max_Attempts, Wait_Seconds )

        Caption_Text = ( Temp_Dir / f"captions.{Code}.vtt" ).read_text( encoding = "utf-8", errors = "replace" )

    Title = Clean_Text( Info.get( "title" ) )
    Uploader = Clean_Text( Info.get( "uploader" ) )
    Upload_Date = Format_Upload_Date( Info.get( "upload_date" ) )

    print( f"[cyan]Title:[/]          {escape( Title )}" )
    print( f"[cyan]Source:[/]         {escape( Uploader )}" )
    print( f"[cyan]Date Published:[/] {Upload_Date}" )

    Markdown = Build_Transcript( Caption_Text, Title, Uploader, Upload_Date, Video_Url, Config )

    File_Name = f"{Upload_Date} - {Uploader.replace( ' ', '_' )} - {Title.replace( ' ', '_' )}.md"
    Output_Path = Output_Dir / File_Name

    Output_Dir.mkdir( parents = True, exist_ok = True )
    Output_Path.write_text( Markdown, encoding = "utf-8" )

    return Output_Path
