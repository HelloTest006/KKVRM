"""Small KKBP 2026 Export Bundles (JSON only) for host tests; the .glb files are empty stand-ins."""

import json
from pathlib import Path

# (id, parent, role, group, translation): a humanoid skeleton in glTF space (Y-up, metres).
SKELETON = [
    ("cf_n_height", None, "body_root", "deform", (0, 0, 0)),
    ("cf_j_hips", "cf_n_height", "hips", "deform", (0, 0.9, 0)),
    ("cf_j_waist01", "cf_j_hips", None, "deform", (0, 0, 0)),
    ("cf_j_spine01", "cf_j_hips", "spine", "deform", (0, 0.1, 0)),
    ("cf_j_spine02", "cf_j_spine01", "chest", "deform", (0, 0.15, 0)),
    ("cf_j_neck", "cf_j_spine02", "neck", "deform", (0, 0.2, 0)),
    ("cf_j_head", "cf_j_neck", "head", "deform", (0, 0.08, 0)),
    ("cf_j_arm00_L", "cf_j_spine02", "left_upper_arm", "deform", (0.15, 0.15, 0)),
    ("cf_j_forearm01_L", "cf_j_arm00_L", "left_lower_arm", "deform", (0.25, 0, 0)),
    ("cf_j_hand_L", "cf_j_forearm01_L", "left_hand", "deform", (0.22, 0, 0)),
    ("cf_j_thumb01_L", "cf_j_hand_L", "left_thumb_proximal", "deform", (0.02, 0, 0.02)),
    ("cf_j_arm00_R", "cf_j_spine02", "right_upper_arm", "deform", (-0.15, 0.15, 0)),
    ("cf_j_forearm01_R", "cf_j_arm00_R", "right_lower_arm", "deform", (-0.25, 0, 0)),
    ("cf_j_hand_R", "cf_j_forearm01_R", "right_hand", "deform", (-0.22, 0, 0)),
    ("cf_j_thigh00_L", "cf_j_hips", "left_upper_leg", "deform", (0.08, -0.05, 0)),
    ("cf_j_leg01_L", "cf_j_thigh00_L", "left_lower_leg", "deform", (0, -0.4, 0)),
    ("cf_j_foot_L", "cf_j_leg01_L", "left_foot", "deform", (0, -0.4, 0)),
    ("cf_j_thigh00_R", "cf_j_hips", "right_upper_leg", "deform", (-0.08, -0.05, 0)),
    ("cf_j_leg01_R", "cf_j_thigh00_R", "right_lower_leg", "deform", (0, -0.4, 0)),
    ("cf_j_foot_R", "cf_j_leg01_R", "right_foot", "deform", (0, -0.4, 0)),
    ("cf_j_bust01_L", "cf_j_spine02", "left_breast", "breast", (0.05, 0.05, 0.08)),
    ("cf_j_bust02_L", "cf_j_bust01_L", None, "breast", (0, 0, 0.03)),
    ("cf_j_bust03_L", "cf_j_bust02_L", None, "breast", (0, 0, 0.03)),
    ("cf_J_hairB_00", "cf_j_head", None, "hair", (0, 0.05, -0.08)),
    ("cf_J_hairB_01", "cf_J_hairB_00", None, "hair", (0, -0.1, 0)),
    ("cf_J_hairB_02", "cf_J_hairB_01", None, "hair", (0, -0.1, 0)),
    ("cf_j_sk_00_00", "cf_j_waist01", None, "skirt", (0, -0.05, 0.1)),
    ("cf_j_sk_00_01", "cf_j_sk_00_00", None, "skirt", (0, -0.1, 0.02)),
    ("ct_clothesTop", "cf_j_spine02", None, "accessory", (0, 0, 0)),
    ("ribbon_00", "ct_clothesTop", None, "accessory", (0, 0, 0.1)),
    ("ribbon_01", "ribbon_00", None, "accessory", (0, -0.05, 0)),
    ("ca_slot00", "cf_j_head", None, "accessory", (0, 0.1, 0)),
    ("acc_chain_00", "ca_slot00", None, "accessory", (0, -0.03, 0)),
    ("acc_chain_01", "acc_chain_00", None, "accessory", (0, -0.03, 0)),
]


def chain(root, bones, outfit=None, colliders=(), weight=1.0):
    return {"root": root, "outfit": outfit, "gravity": [0, 0, 0], "force": [0, 0, 0], "end_length": 0,
            "end_offset": [0, 0, 0], "weight": weight, "colliders": list(colliders), "exclusions": [],
            "particles": [{"bone": bone, "damping": 0.1, "elasticity": 0.1, "stiffness": 0.1, "inert": 0, "radius": 0}
                          for bone in bones]}


CHAINS = [
    chain("cf_J_hairB_00", ["cf_J_hairB_00", "cf_J_hairB_01", "cf_J_hairB_02"], outfit=0, colliders=["head_col"]),
    chain("cf_j_sk_00_00", ["cf_j_sk_00_00", "cf_j_sk_00_01"], outfit=0),
    chain("ribbon_00", ["ribbon_00", "ribbon_01"], outfit=0),
    chain("acc_chain_00", ["acc_chain_00", "acc_chain_01"], outfit=1),
]

COLLIDERS = [
    {"name": "head_col", "outfit": None, "bone": "cf_j_head", "center": [0, 0.1, 0], "rotation": [0, 0, 0, 1],
     "radius": 0.09, "height": 0, "direction": "y", "bound": "outside"},
]


def write_bundle(root, name="20261213120000_Mika", character="Mika", schema="1.6", game="KKS",
                 outfits=(0, 1), card=True, chains=CHAINS, colliders=COLLIDERS, manifest=True):
    folder = Path(root) / name
    folder.mkdir(parents=True)
    bones = [{"id": bone, "name": bone, "parent": parent, "group": group, "translation": list(translation),
              "rotation": [0, 0, 0, 1], "scale": [1, 1, 1], **({"role": role} if role else {})}
             for bone, parent, role, group, translation in SKELETON]
    (folder / "skeleton.json").write_text(json.dumps({"bones": bones}), encoding="utf-8")
    (folder / "physics.json").write_text(json.dumps({"chains": list(chains), "colliders": list(colliders)}), encoding="utf-8")
    materials = [
        {"id": "cf_m_skin_body", "name": "cf_m_skin_body", "shader": "Shader Forge/main_skin", "role": "body",
         "blend_mode": "opaque", "colors": {}, "floats": {}, "vectors": {}, "textures": []},
        {"id": "c_m_top", "name": "c_m_top", "shader": "Shader Forge/main_item", "blend_mode": "cutout",
         "colors": {}, "floats": {}, "vectors": {}, "textures": []},
        {"id": "c_m_hitomi", "name": "c_m_hitomi", "shader": "Shader Forge/main_eye", "role": "eye_l",
         "blend_mode": "alpha", "colors": {}, "floats": {}, "vectors": {}, "textures": []},
    ]
    (folder / "materials.json").write_text(json.dumps({"materials": materials}), encoding="utf-8")
    (folder / "body.glb").write_bytes(b"glTF")
    passes = [{"kind": "body", "outfit": None, "mesh": "body.glb", "data": "body.json"}]
    for index in outfits:
        (folder / "outfits" / f"{index:02d}").mkdir(parents=True)
        (folder / "outfits" / f"{index:02d}" / "outfit.glb").write_bytes(b"glTF")
        passes.append({"kind": "outfit", "outfit": index, "mesh": f"outfits/{index:02d}/outfit.glb",
                       "data": f"outfits/{index:02d}/outfit.json"})
    if card:
        (folder / "card.png").write_bytes(b"PNG KoiKatuCharaSun")
    if manifest:
        (folder / "manifest.json").write_text(json.dumps({
            "game": game, "schema_version": schema, "exporter": {"name": "KKBP", "version": "2026.12.13"},
            "exported_at": "2026-12-13T12:00:00Z", "character_name": character, "card": "card.png" if card else None,
            "options": {"all_outfits": True, "all_variations": False, "physics": True,
                        "enabled_shape_keys": False, "current_pose": False},
            "passes": passes}), encoding="utf-8")
    return folder
