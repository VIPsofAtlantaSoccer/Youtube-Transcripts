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

# Limits carried over from the original script
Max_Overlap_Words = 30
Max_Orphan_Words = 4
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
# Get the text of one caption
# - Prefers lines without "<" tags, which are the clean copies in YouTube auto-captions
# - If every line has tags, strips the tags instead
# Returns the caption text, which may be empty
#---------------------------------------------------------------------------------------------------------------#
def Clean_Cue_Text( Text_Lines : list[ str ] ) -> str:

    Clean_Lines = [ Line for Line in Text_Lines if ( "<" not in Line ) ]

    if ( len( Clean_Lines ) == 0 ):
        Clean_Lines = [ Tag_Re.sub( "", Line ) for Line in Text_Lines ]

    return Collapse_Spaces( " ".join( Clean_Lines ) )


#---------------------------------------------------------------------------------------------------------------#
# Read the captions, skipping empty ones and back-to-back repeats
# Returns list of dicts with keys: Start_Seconds, Timestamp, Text
#---------------------------------------------------------------------------------------------------------------#
def Parse_Cues( Caption_Text : str ) -> list[ dict[ str, Any ] ]:

    Lines = Caption_Text.splitlines( )
    Cues = [ ]
    Last_Text = ""
    Index = 0

    while ( Index < len( Lines ) ):

        Match = Cue_Time_Re.match( Lines[ Index ].strip( ) )
        Index += 1

        if ( not Match ):
            continue

        # Caption text runs until the next blank line
        Text_Lines = [ ]

        while ( Index < len( Lines ) and len( Lines[ Index ].strip( ) ) > 0 ):
            Text_Lines.append( Lines[ Index ] )
            Index += 1

        Text = Clean_Cue_Text( Text_Lines )

        if ( len( Text ) == 0 or Text == Last_Text ):
            continue

        Last_Text = Text

        # Converts "&gt;&gt;" speaker markers back to ">>"
        Text = Collapse_Spaces( html.unescape( Text ) )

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
# Remove words from the start of New_Text that repeat the end of Existing_Text
# Returns the remaining new text, which may be empty
#---------------------------------------------------------------------------------------------------------------#
def Remove_Overlap( Existing_Text : str, New_Text : str ) -> str:

    def Bare_Words( Words : list[ str ] ) -> list[ str ]:
        return [ re.sub( r"^\W+|\W+$", "", Word ).lower( ) for Word in Words ]

    New_Words = New_Text.split( )
    Existing_End = Bare_Words( Existing_Text.split( )[ -Max_Overlap_Words: ] )
    New_Start = Bare_Words( New_Words[ :Max_Overlap_Words ] )

    for Count in range( min( len( Existing_End ), len( New_Start ) ), 0, -1 ):
        if ( Existing_End[ -Count: ] == New_Start[ :Count ] ):
            return " ".join( New_Words[ Count: ] )

    return New_Text


#---------------------------------------------------------------------------------------------------------------#
# Group captions into paragraphs
# - Starts a new paragraph on a speaker change (">>"), a long gap, or a sentence end once long enough
# Returns list of dicts with keys: Timestamp, Text
#---------------------------------------------------------------------------------------------------------------#
def Group_Cues( Cues : list[ dict[ str, Any ] ], Gap_Seconds : float, Min_Chars : int ) -> list[ dict[ str, str ] ]:

    Paragraphs = [ ]
    Text = ""
    Timestamp = ""
    Last_Start = None

    for Cue in Cues:

        Cue_Text = Cue[ "Text" ]
        Is_Speaker_Change = Cue_Text.startswith( ">>" )

        if ( Is_Speaker_Change ):
            Cue_Text = Cue_Text[ 2: ].strip( )

        Is_Long_Gap = ( Last_Start is not None and Cue[ "Start_Seconds" ] - Last_Start >= Gap_Seconds )
        Is_Long_Enough = ( len( Text ) >= Min_Chars and bool( Sentence_End_Re.search( Text ) ) )

        if ( len( Text ) > 0 and ( Is_Speaker_Change or Is_Long_Gap or Is_Long_Enough ) ):
            Paragraphs.append( { "Timestamp": Timestamp, "Text": Text } )
            Text = ""

        if ( len( Text ) == 0 ):
            Timestamp = Cue[ "Timestamp" ]

        Text = Collapse_Spaces( Text + " " + Remove_Overlap( Text, Cue_Text ) )
        Last_Start = Cue[ "Start_Seconds" ]

    if ( len( Text ) > 0 ):
        Paragraphs.append( { "Timestamp": Timestamp, "Text": Text } )

    return Paragraphs


#---------------------------------------------------------------------------------------------------------------#
# Rejoin sentences that were split only because of a gap between captions
# Returns new list of paragraphs
#---------------------------------------------------------------------------------------------------------------#
def Merge_Fragments( Paragraphs : list[ dict[ str, str ] ] ) -> list[ dict[ str, str ] ]:

    Merged = [ ]

    for Paragraph in Paragraphs:

        Text = Paragraph[ "Text" ]

        if ( len( Merged ) > 0 ):

            Previous_Text = Merged[ -1 ][ "Text" ]
            Is_Fragment = (
                bool( re.match( r"[a-z]", Text ) )
                or len( Normalize_Words( Text ) ) <= Max_Fragment_Words
            )

            if ( Is_Fragment and not Sentence_End_Re.search( Previous_Text ) ):
                Merged[ -1 ][ "Text" ] = Collapse_Spaces(
                    Previous_Text + " " + Remove_Overlap( Previous_Text, Text )
                )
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
# Check for a few leftover words that repeat the end of the previous paragraph
# Returns True/False
#---------------------------------------------------------------------------------------------------------------#
def Is_Orphan_Duplicate( Previous_Text : str, Text : str ) -> bool:

    Words = Normalize_Words( Text )

    if ( len( Words ) == 0 or len( Words ) > Max_Orphan_Words ):
        return False

    return Normalize_Words( Previous_Text )[ -len( Words ): ] == Words


#---------------------------------------------------------------------------------------------------------------#
# Drop noise blocks and leftover repeats
# Returns new list of paragraphs
#---------------------------------------------------------------------------------------------------------------#
def Filter_Paragraphs( Paragraphs : list[ dict[ str, str ] ], Noise_Tags : list[ str ] ) -> list[ dict[ str, str ] ]:

    Kept = [ ]

    for Paragraph in Paragraphs:

        if ( Is_Noise( Paragraph[ "Text" ], Noise_Tags ) ):
            continue

        if ( len( Kept ) > 0 and Is_Orphan_Duplicate( Kept[ -1 ][ "Text" ], Paragraph[ "Text" ] ) ):
            continue

        Kept.append( Paragraph )

    return Kept


#---------------------------------------------------------------------------------------------------------------#
# Build the finished transcript: a metadata table, then timestamped paragraphs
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

    Paragraphs = Group_Cues( Parse_Cues( Caption_Text ), Settings[ "gap_seconds" ], Settings[ "min_chars" ] )
    Paragraphs = Merge_Fragments( Paragraphs )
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

    for Paragraph in Paragraphs:
        Output_Lines += [ "", f"*[{Paragraph[ 'Timestamp' ]}]*", "", Paragraph[ "Text" ] ]

    return "\n".join( Output_Lines ) + "\n"
