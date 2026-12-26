#---------------------------------------------------------------------------------------------------------------#
# Load settings from config.toml
#
# Usage:
#   from Config import Load_Config
#   Config = Load_Config( )
#   Config[ "download" ][ "max_attempts" ]
#---------------------------------------------------------------------------------------------------------------#

import tomllib
from pathlib import Path
from typing import Any

Default_Config_Path = Path( __file__ ).resolve( ).parent / "config.toml"


#---------------------------------------------------------------------------------------------------------------#
# Read the TOML file and turn the output settings into full paths
# Returns the settings dict
#---------------------------------------------------------------------------------------------------------------#
def Load_Config( Config_Path : Path = Default_Config_Path ) -> dict[ str, Any ]:

    Config_Path = Path( Config_Path ).resolve( )

    with Config_Path.open( "rb" ) as File:
        Config = tomllib.load( File )

    Output = Config[ "output" ]
    Output[ "dir" ] = Config_Path.parent / Output[ "dir" ]
    Output[ "state_file" ] = Output[ "dir" ] / Output[ "state_file" ]

    return Config
