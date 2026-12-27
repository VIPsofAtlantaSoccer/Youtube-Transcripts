#---------------------------------------------------------------------------------------------------------------#
# Turn raw YouTube captions (SRT or VTT text) into a readable Markdown transcript
#
# Works on text only. Does not download, read, or write files.
#
# Usage:
#   from Transcript import Build_Transcript
#   Markdown = Build_Transcript( Caption_Text, Title, Uploader, Upload_Date, Video_Url, Config )
#---------------------------------------------------------------------------------------------------------------#

import html
import re
from typing import Any

# 00:00:05.190 --> 00:00:05.200 align:start position:0%   (SRT uses a comma before the milliseconds)
Cue_Time_Re = re.compile(
    r"^(\d{2}):(\d{2}):(\d{2})[.,](\d{3})\s+-->\s+\d{2}:\d{2}:\d{2}[.,]\d{3}"
)

Tag_Re = re.compile( r"<[^>]+>" )
Sentence_End_Re = re.compile( r'[.!?]["\']?$' )

# The space between two sentences. Skips names and titles such as "St. Louis"
Sentence_Gap_Re = re.compile( r"(?<=[.!?])(?<!\bSt\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bDr\.)(?<!\bMrs\.)\s+(?=[A-Z])" )

# Put next to the timestamp when YouTube marks a new speaker with ">>"
Speaker_Change_Label = " (speaker change)"

# Limits carried over from the original script
Max_Fragment_Words = 12
Max_Noise_Words = 6
Max_Mixed_Noise_Words = 3


#---------------------------------------------------------------------------------------------------------------#
# Collapse all whitespace to single spaces
# Returns the cleaned string
#---------------------------------------------------------------------------------------------------------------#
def Collapse_Spaces( Value : str ) -> str:

    return re.sub( r"\s+", " ", Value ).strip( )


#---------------------------------------------------------------------------------------------------------------#
# Split text into lowercase words, ignoring punctuation
# Returns list of words
#---------------------------------------------------------------------------------------------------------------#
def Normalize_Words( Value : str ) -> list[ str ]:

    return re.findall( r"[A-Za-z0-9']+", Value.lower( ) )


#---------------------------------------------------------------------------------------------------------------#
# Strip tags and extra spaces from one caption line, and turn "&gt;&gt;" speaker markers back into ">>"
# Returns the cleaned line, which may be empty
#---------------------------------------------------------------------------------------------------------------#
def Clean_Line( Line : str ) -> str:

    return Collapse_Spaces( html.unescape( Tag_Re.sub( "", Line ) ) )


#---------------------------------------------------------------------------------------------------------------#
# Remove the lines at the start of a caption that were already on screen in the previous caption
# Returns only the new lines
#---------------------------------------------------------------------------------------------------------------#
def Get_New_Lines( Previous_Lines : list[ str ], Lines : list[ str ] ) -> list[ str ]:

    for Count in range( min( len( Previous_Lines ), len( Lines ) ), 0, -1 ):
        if ( Previous_Lines[ -Count: ] == Lines[ :Count ] ):
            return Lines[ Count: ]

    return Lines


#---------------------------------------------------------------------------------------------------------------#
# Read the captions, keeping each line once
# - YouTube's automatic captions scroll, so the same line is shown in several captions in a row
# - Captions written by the uploader don't scroll, so nothing is skipped
# Returns list of dicts with keys: Start_Seconds, Timestamp, Text
#---------------------------------------------------------------------------------------------------------------#
def Parse_Cues( Caption_Text : str ) -> list[ dict[ str, Any ] ]:

    Lines = Caption_Text.splitlines( )
    Cues = [ ]
    Is_Scrolling = ( "<c>" in Caption_Text )
    Previous_Lines = [ ]
    Index = 0

    while ( Index < len( Lines ) ):

        Match = Cue_Time_Re.match( Lines[ Index ].strip( ) )
        Index += 1

        if ( not Match ):
            continue

        # Caption text runs until the next empty line. A line with only a space is part of the caption
        Text_Lines = [ ]

        while ( Index < len( Lines ) and Lines[ Index ] != "" ):
            Text_Lines.append( Clean_Line( Lines[ Index ] ) )
            Index += 1

        Text_Lines = [ Line for Line in Text_Lines if ( len( Line ) > 0 ) ]
        New_Lines = Text_Lines

        if ( Is_Scrolling ):
            New_Lines = Get_New_Lines( Previous_Lines, Text_Lines )
            Previous_Lines = Text_Lines

        Text = " ".join( New_Lines )

        if ( len( Text ) == 0 ):
            continue

        Hours, Minutes, Seconds, Milliseconds = [ int( Part ) for Part in Match.groups( ) ]

        if ( Hours > 0 ):
            Timestamp = f"{Hours}:{Minutes:02d}:{Seconds:02d}"
        else:
            Timestamp = f"{Minutes:02d}:{Seconds:02d}"

        Cues.append(
            {
                "Start_Seconds": Hours * 3600 + Minutes * 60 + Seconds + Milliseconds / 1000.0,
                "Timestamp": Timestamp,
                "Text": Text
            }
        )

    return Cues


#---------------------------------------------------------------------------------------------------------------#
# Group captions into paragraphs
# - Starts a new paragraph on a speaker change (">>"), a long gap, or a sentence end once long enough
# - Also starts one at the maximum length, for captions that have no punctuation
# Returns list of dicts with keys: Timestamp, Text, Is_Speaker_Change
#---------------------------------------------------------------------------------------------------------------#
def Group_Cues(
    Cues : list[ dict[ str, Any ] ],
    Gap_Seconds : float,
    Min_Chars : int,
    Max_Chars : int
) -> list[ dict[ str, Any ] ]:

    Paragraphs = [ ]
    Is_Speaker_Change = False
    Last_Start = None

    for Cue in Cues:

        # A caption can hold more than one speaker. Everything after a ">>" is someone new
        for Part_Index, Part in enumerate( re.split( r">>+", Cue[ "Text" ] ) ):

            if ( Part_Index > 0 ):
                Is_Speaker_Change = True

            # Sentences often end in the middle of a caption, so check each one
            for Sentence in Sentence_Gap_Re.split( Part.strip( ) ):

                # The words after a ">>" can also be in the next caption
                if ( len( Sentence ) == 0 ):
                    continue

                Text = Paragraphs[ -1 ][ "Text" ] if ( len( Paragraphs ) > 0 ) else ""

                Is_Long_Gap = ( Last_Start is not None and Cue[ "Start_Seconds" ] - Last_Start >= Gap_Seconds )
                Is_Long_Enough = ( len( Text ) >= Min_Chars and bool( Sentence_End_Re.search( Text ) ) )
                Is_Too_Long = ( len( Text ) >= Max_Chars )

                if ( len( Text ) == 0 or Is_Speaker_Change or Is_Long_Gap or Is_Long_Enough or Is_Too_Long ):
                    Paragraphs.append(
                        {
                            "Timestamp": Cue[ "Timestamp" ],
                            "Text": Sentence,
                            "Is_Speaker_Change": Is_Speaker_Change and len( Paragraphs ) > 0
                        }
                    )
                else:
                    Paragraphs[ -1 ][ "Text" ] = Text + " " + Sentence

                Is_Speaker_Change = False
                Last_Start = Cue[ "Start_Seconds" ]

    return Paragraphs


#---------------------------------------------------------------------------------------------------------------#
# Rejoin sentences that were split only because of a gap between captions
# - A paragraph at the maximum length only takes back a few leftover words
# - Never joins two speakers
# Returns new list of paragraphs
#---------------------------------------------------------------------------------------------------------------#
def Merge_Fragments( Paragraphs : list[ dict[ str, Any ] ], Max_Chars : int ) -> list[ dict[ str, Any ] ]:

    Merged = [ ]

    for Paragraph in Paragraphs:

        Text = Paragraph[ "Text" ]

        if ( len( Merged ) > 0 ):

            Previous_Text = Merged[ -1 ][ "Text" ]
            Is_Short = ( len( Normalize_Words( Text ) ) <= Max_Fragment_Words )
            Starts_Lower = bool( re.match( r"[a-z]", Text ) )

            if (
                ( Is_Short or ( Starts_Lower and len( Previous_Text ) < Max_Chars ) )
                and not Paragraph[ "Is_Speaker_Change" ]
                and not Sentence_End_Re.search( Previous_Text )
            ):
                Merged[ -1 ][ "Text" ] = Previous_Text + " " + Text
                continue

        Merged.append( dict( Paragraph ) )

    return Merged


#---------------------------------------------------------------------------------------------------------------#
# Check for a short block of non-speech, such as "[music]"
# Returns True/False
#---------------------------------------------------------------------------------------------------------------#
def Is_Noise( Text : str, Noise_Tags : list[ str ] ) -> bool:

    Word_Count = len( Normalize_Words( Text ) )

    if ( Word_Count == 0 ):
        return True

    Matches = [ Tag in Noise_Tags for Tag in re.findall( r"\[([^\]]+)\]", Text.lower( ) ) ]

    if ( len( Matches ) == 0 ):
        return False

    if ( all( Matches ) ):
        return Word_Count <= Max_Noise_Words

    return any( Matches ) and Word_Count <= Max_Mixed_Noise_Words


#---------------------------------------------------------------------------------------------------------------#
# Drop noise blocks
# Returns new list of paragraphs
#---------------------------------------------------------------------------------------------------------------#
def Filter_Paragraphs( Paragraphs : list[ dict[ str, Any ] ], Noise_Tags : list[ str ] ) -> list[ dict[ str, Any ] ]:

    return [ Paragraph for Paragraph in Paragraphs if ( not Is_Noise( Paragraph[ "Text" ], Noise_Tags ) ) ]


#---------------------------------------------------------------------------------------------------------------#
# Build the finished transcript: a metadata table, then the paragraphs
# - Timestamps go at the start and at each speaker change
# - If the captions don't mark speakers, every paragraph gets one
# Returns Markdown text
#---------------------------------------------------------------------------------------------------------------#
def Build_Transcript(
    Caption_Text : str,
    Title : str,
    Uploader : str,
    Upload_Date : str,
    Video_Url : str,
    Config : dict[ str, Any ]
) -> str:

    Settings = Config[ "paragraphs" ]

    Paragraphs = Group_Cues(
        Parse_Cues( Caption_Text ),
        Settings[ "gap_seconds" ],
        Settings[ "min_chars" ],
        Settings[ "max_chars" ]
    )
    Paragraphs = Merge_Fragments( Paragraphs, Settings[ "max_chars" ] )
    Paragraphs = Filter_Paragraphs( Paragraphs, Config[ "cleanup" ][ "noise_tags" ] )

    Output_Lines = [
        "",
        "| Field | Value |",
        "|---|---|",
        f"| Title | {Title} |",
        f"| Source | {Uploader} |",
        f"| Date Published | {Upload_Date} |",
        f"| Link | {Video_Url} |"
    ]

    Has_Speakers = any( Paragraph[ "Is_Speaker_Change" ] for Paragraph in Paragraphs )

    for Index, Paragraph in enumerate( Paragraphs ):

        if ( Index == 0 or Paragraph[ "Is_Speaker_Change" ] or not Has_Speakers ):
            Label = Speaker_Change_Label if ( Paragraph[ "Is_Speaker_Change" ] ) else ""
            Output_Lines += [ "", f"*[{Paragraph[ 'Timestamp' ]}]{Label}*" ]

        Output_Lines += [ "", Paragraph[ "Text" ] ]

    return "\n".join( Output_Lines ) + "\n"
