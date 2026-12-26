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
# Find the downloaded caption file, preferring languages in the order they are configured
# Returns the file path
#---------------------------------------------------------------------------------------------------------------#
def Find_Caption_File( Folder : Path, Languages : list[ str ] ) -> Path:

    for Language in Languages:
        Caption_Path = Folder / f"captions.{Language}.vtt"
        if ( Caption_Path.exists( ) ):
            return Caption_Path

    Caption_Paths = sorted( Folder.glob( "captions.*.vtt" ) )

    if ( len( Caption_Paths ) == 0 ):
        raise RuntimeError( f"No captions found for: {', '.join( Languages )}" )

    return Caption_Paths[ 0 ]


#---------------------------------------------------------------------------------------------------------------#
# Download one video's captions, clean them up, and save them as YYYY-MM-DD - Uploader - Title.md
# - Uses captions written by the uploader if there are any, otherwise YouTube's automatic ones
# - The video's temp folder is always deleted, even after an error or Ctrl+C
# Returns the output path
#---------------------------------------------------------------------------------------------------------------#
def Download_Transcript( Video_Url : str, Config : dict[ str, Any ] ) -> Path:

    Languages = Config[ "youtube" ][ "subtitle_languages" ]
    Max_Attempts = Config[ "download" ][ "max_attempts" ]
    Wait_Seconds = Config[ "download" ][ "retry_wait_seconds" ]
    Output_Dir = Config[ "output" ][ "dir" ]

    Temp_Root.mkdir( exist_ok = True )

    with tempfile.TemporaryDirectory( dir = Temp_Root ) as Temp_Name:

        Temp_Dir = Path( Temp_Name )

        YDL_Options = {
            "skip_download": True,
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": Languages,
            "subtitlesformat": "vtt",
            "outtmpl": str( Temp_Dir / "captions.%(ext)s" ),
            "noprogress": True,
        }

        with yt_dlp.YoutubeDL( YDL_Options ) as YDL:

            Info = Run_With_Retries(
                lambda: YDL.extract_info( Video_Url, download = False ), Max_Attempts, Wait_Seconds
            )
            Run_With_Retries( lambda: YDL.process_info( Info ), Max_Attempts, Wait_Seconds )

        Caption_Text = Find_Caption_File( Temp_Dir, Languages ).read_text( encoding = "utf-8", errors = "replace" )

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
