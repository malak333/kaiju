"""Brings the sounds of the match from Art/Generated into Unreal and puts them into /Game/Match/DA_Match.

Run Scripts/art/make_match_sounds.py first. The numbers in DA_Match are left alone if it is there already:
KAIJU_RESET_MATCH=1 puts the match's rules and the computer opponent's skill back to the starting numbers in the code.
"""
import os
import sys
import unreal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kaiju_tools import *

FOLDER = "/Game/Match"
PATH = f"{FOLDER}/DA_Match"
SOUNDS = {"bell": "Bell", "count": "Count", "fight": "Fight", "thunder": "Thunder", "falls": "Falls", "knocked_out": "KnockedOut",
          "ultimate_ready": "UltimateReady", "menu_move": "MenuMove", "menu_choose": "MenuChoose", "menu_back": "MenuBack"}

if os.environ.get("KAIJU_RESET_MATCH") and assets.does_asset_exist(PATH):
    assets.delete_asset(PATH)
if assets.does_asset_exist(PATH):
    data = assets.load_asset(PATH)
else:
    factory = unreal.DataAssetFactory()
    factory.set_editor_property("data_asset_class", unreal.KaijuMatchData)
    data = tools.create_asset("DA_Match", FOLDER, unreal.KaijuMatchData, factory)
if data is None:
    raise RuntimeError(f"could not create {PATH}")
for key, name in SOUNDS.items():
    if not os.path.exists(f"{SOURCE}/Match_{name}.wav"):
        unreal.log_warning(f"KAIJU skipped Match_{name}: not made")
        continue
    wave = bring(f"Match_{name}.wav", FOLDER)
    # Ready the moment it is needed.
    wave.set_editor_property("loading_behavior", unreal.SoundWaveLoadingBehavior.FORCE_INLINE)
    save(wave)
    data.set_editor_property(key, wave)
save(data)
unreal.log("KAIJU match ready")
