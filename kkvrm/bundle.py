"""Read KKBP Export Bundles (KKBP 2026.x) with the standard library only.

An Export Bundle is the folder the KKBP 2026 exporters write: ``manifest.json`` (written last, so a
folder without it is an unfinished export), ``skeleton.json``, ``materials.json``, ``physics.json``,
``expressions.json`` and one ``.glb`` per Pass. The Schema Version's major number decides whether a
bundle can be read; unknown fields are ignored, as the contract requires of readers.

The functions here feed the lightweight ``inspect``/``list`` commands and, inside Blender, the
physics and material planning. They never touch the ``.glb`` files.
"""

import json
import math
from pathlib import Path

from .bones import HUMANOID, REQUIRED

MANIFEST = "manifest.json"
SUPPORTED_MAJOR = 1
# The newest Schema Version this release knows: KKBP 2026.12.13 writes 1.6.
KNOWN_MINOR = 6
GAMES = ("KK", "KKS", "SVS")
GAME_NAMES = {"KK": "koikatsu", "KKS": "sunshine", "SVS": "svs"}

# Bone Roles are Unity's HumanBodyBones; VRM 1.0 numbers the thumb from the metacarpal.
ROLE_TO_SLOT = {role: role for role in HUMANOID}
for _side in ("left", "right"):
    ROLE_TO_SLOT.update({f"{_side}_thumb_proximal": f"{_side}_thumb_metacarpal",
                         f"{_side}_thumb_intermediate": f"{_side}_thumb_proximal",
                         f"{_side}_thumb_distal": f"{_side}_thumb_distal"})
    ROLE_TO_SLOT.pop(f"{_side}_thumb_metacarpal", None)

# KKBP's readable names for bones with a Bone Role (importer bone_names.py), which Export Prep's VRM
# target gives the skeleton. It also renames the pelvis to Hips after removing the hips bone.
_SIDES = (("left", "Left", "L"), ("right", "Right", "R"))
_FINGERS = (("index", "IndexFinger"), ("middle", "MiddleFinger"), ("ring", "RingFinger"), ("little", "LittleFinger"))
_JOINTS = ("proximal", "intermediate", "distal")
ROLE_NAMES = {
    "body_root": "Center", "hips": "Hips", "spine": "Spine", "chest": "Chest", "upper_chest": "Upper Chest",
    "neck": "Neck", "head": "Head",
    **{f"{side}_{part}": f"{word} {name}" for side, word, _ in _SIDES for part, name in (
        ("shoulder", "shoulder"), ("upper_arm", "arm"), ("lower_arm", "elbow"), ("hand", "wrist"),
        ("upper_leg", "leg"), ("lower_leg", "knee"), ("foot", "ankle"), ("toes", "toe"), ("eye", "Eye"))},
    **{f"{side}_thumb_{joint}": f"Thumb{i}_{s}" for side, _, s in _SIDES for i, joint in enumerate(_JOINTS)},
    **{f"{side}_{finger}_{joint}": f"{name}{i + 1}_{s}" for side, _, s in _SIDES for finger, name in _FINGERS
       for i, joint in enumerate(_JOINTS)},
}
PELVIS = "cf_j_waist01"


def exported_names(records):
    """Bundle bone Id -> its name after KKBP Export Prep for VRM, for the bones it renames."""
    names = {record["name"]: ROLE_NAMES[record["role"]] for record in records if record.get("role") in ROLE_NAMES}
    if any(record["name"] == PELVIS for record in records):
        names[PELVIS] = "Hips"
    return names


GROUP_CATEGORY = {"hair": "hair", "skirt": "skirt", "breast": "bust"}
CLOTH_TOKENS = ("ct_clothes", "ct_bra", "ct_shorts", "ct_socks", "ct_shoes", "ct_gloves", "ct_panst",
                "ribbon", "scarf", "cape", "cloth", "coat", "hem")
ACCESSORY_TOKENS = ("ca_slot", "ct_acc", "accessory")
BLEND_MODES = {"opaque": "OPAQUE", "cutout": "MASK", "alpha": "BLEND", "glasses": "BLEND"}
SKIN_ROLES = ("body", "face")
EYE_ROLES = ("eyebrow", "eyelash", "eyelid", "eyeline_upper", "eyeline_lower", "eyeline_shadow", "nose_line",
             "eye_white", "eye_l", "eye_r", "gag_eyes", "tears")


class BundleError(ValueError):
    pass


def is_bundle(folder):
    return (Path(folder) / MANIFEST).is_file()


def is_unfinished_bundle(folder):
    """An exporter is still writing (or crashed): pass files exist but the manifest does not."""
    folder = Path(folder)
    return not is_bundle(folder) and (folder / "body.glb").is_file()


def _read(folder, name, required=True):
    path = Path(folder) / name
    if not path.is_file():
        if required:
            raise BundleError(f"Export Bundle is missing {name}: {folder}")
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, UnicodeError) as exc:
        raise BundleError(f"cannot read {name}: {exc}") from exc
    if not isinstance(data, dict):
        raise BundleError(f"{name} must hold a JSON object")
    return data


def parse_version(text):
    if not isinstance(text, str):
        raise BundleError("manifest schema_version must be a string such as \"1.6\"")
    parts = text.split(".")
    if len(parts) != 2 or not all(part.isdigit() for part in parts):
        raise BundleError(f"invalid schema_version: {text!r}")
    return int(parts[0]), int(parts[1])


def read_manifest(folder):
    manifest = _read(folder, MANIFEST)
    major, minor = parse_version(manifest.get("schema_version"))
    if major != SUPPORTED_MAJOR:
        raise BundleError(f"Export Bundle schema {major}.{minor} is not supported; KKVRM reads {SUPPORTED_MAJOR}.x. "
                          "Update KKVRM, or export with a matching KKBP release.")
    if manifest.get("game") not in GAMES:
        raise BundleError(f"unknown game in manifest: {manifest.get('game')!r}")
    passes = manifest.get("passes")
    if not isinstance(passes, list) or not passes or not isinstance(passes[0], dict) or passes[0].get("kind") != "body":
        raise BundleError("manifest must list the body pass first")
    return manifest


def info(folder):
    """A summary of a bundle for listings and reports; never raises for a readable manifest."""
    folder = Path(folder)
    manifest = read_manifest(folder)
    major, minor = parse_version(manifest["schema_version"])
    exporter = manifest.get("exporter") if isinstance(manifest.get("exporter"), dict) else {}
    outfits = sorted(item["outfit"] for item in manifest["passes"]
                     if isinstance(item, dict) and item.get("kind") == "outfit" and isinstance(item.get("outfit"), int))
    card = folder / "card.png" if manifest.get("card") == "card.png" and (folder / "card.png").is_file() else None
    options = manifest.get("options") if isinstance(manifest.get("options"), dict) else {}
    warnings = []
    if minor > KNOWN_MINOR:
        warnings.append(f"schema {major}.{minor} is newer than KKVRM knows (1.{KNOWN_MINOR}); new fields are ignored")
    if options.get("physics") is False:
        warnings.append("exported with physics off; DynamicBone chains fall back to bone-name detection")
    return {"format": "bundle", "game": manifest["game"], "schema_version": manifest["schema_version"],
            "exporter_version": exporter.get("version"), "exported_at": manifest.get("exported_at"),
            "character_name": manifest.get("character_name") or None, "card": str(card) if card else None,
            "outfits": outfits, "options": options, "warnings": warnings,
            # Schema 1.5 added the Body Without Clothes key, 1.6 the NSFW meshes (KKBP 2026.12.13).
            "features": {"body_without_clothes": minor >= 5, "nsfw_meshes": minor >= 6}}


def character_name(folder):
    try:
        name = read_manifest(folder).get("character_name")
    except BundleError:
        return None
    return name.strip() if isinstance(name, str) and name.strip() else None


def skeleton(folder):
    bones = _read(folder, "skeleton.json").get("bones")
    if not isinstance(bones, list):
        raise BundleError("skeleton.json has no bones array")
    records = []
    for bone in bones:
        if not isinstance(bone, dict) or not isinstance(bone.get("id"), str):
            continue
        parent = bone.get("parent") if isinstance(bone.get("parent"), str) else None
        aliases = [bone["name"]] if isinstance(bone.get("name"), str) and bone["name"] != bone["id"] else []
        records.append({"name": bone["id"], "parent": parent, "aliases": aliases,
                        "role": bone.get("role"), "group": bone.get("group"),
                        "translation": bone.get("translation"), "rotation": bone.get("rotation"),
                        "scale": bone.get("scale"), "game_scale": bone.get("game_scale")})
    return records


def humanoid(records):
    """VRM humanoid slots from Bone Roles, keyed by bundle bone Id."""
    found = {}
    for record in records:
        slot = ROLE_TO_SLOT.get(record.get("role"))
        if slot and slot in HUMANOID:
            found[slot] = record["name"]
    return found, sorted(REQUIRED - set(found))


def _ancestors(name, parents):
    seen = []
    while name and name not in seen:
        seen.append(name)
        name = parents.get(name)
    return seen


def chain_category(root, records_by_id, parents):
    """Physics category of a DynamicBone chain, from Bone Groups and its ancestors' game names."""
    record = records_by_id.get(root) or {}
    group = record.get("group")
    if group in GROUP_CATEGORY:
        return GROUP_CATEGORY[group], "bone-group"
    names = []
    for name in _ancestors(root, parents):
        entry = records_by_id.get(name) or {}
        names.extend(text.lower() for text in [name] + entry.get("aliases", []))
    if any(token in text for text in names for token in CLOTH_TOKENS):
        return "cloth", "bone-path"
    if group == "accessory" or any(token in text for text in names for token in ACCESSORY_TOKENS):
        return "accessory", "bone-group"
    from .physics_sources import classify_source

    return classify_source(root, [])


def _number(value, default=0.0):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return default
    return float(value)


def physics_sources(folder, records=None):
    """``physics.json`` in the shape ``physics_sources.load_sources`` returns for legacy exports."""
    warnings = []
    records = records if records is not None else skeleton(folder)
    by_id = {record["name"]: record for record in records}
    parents = {record["name"]: record["parent"] for record in records}
    try:
        data = _read(folder, "physics.json", required=False) or {}
    except BundleError as exc:
        warnings.append(str(exc))
        data = {}
    dynamics = []
    for index, chain in enumerate(data.get("chains") or []):
        if not isinstance(chain, dict) or not isinstance(chain.get("root"), str):
            warnings.append(f"physics chain {index} has no root")
            continue
        root = chain["root"]
        particles = [item for item in chain.get("particles") or [] if isinstance(item, dict)]
        bones = [item["bone"] for item in particles if isinstance(item.get("bone"), str)]
        if root not in bones:
            bones.insert(0, root)
        category, evidence = chain_category(root, by_id, parents)
        outfit = chain.get("outfit") if isinstance(chain.get("outfit"), int) else None
        dynamics.append({
            "name": root, "root": root, "category": category, "evidence": evidence,
            "coordinate": outfit, "bones": list(dict.fromkeys(bones)),
            "exclusions": [item for item in chain.get("exclusions") or [] if isinstance(item, str)],
            "enabled": _number(chain.get("weight"), 1.0) > 0,
            "renderers": [], "materials": [],
            "colliders": [item for item in chain.get("colliders") or [] if isinstance(item, str)],
            "data": {"end_length": _number(chain.get("end_length")), "end_offset": chain.get("end_offset"),
                     "gravity": chain.get("gravity"), "force": chain.get("force")},
        })
    colliders = [item for item in data.get("colliders") or [] if isinstance(item, dict) and isinstance(item.get("name"), str)]
    return {"format": "bundle", "dynamics": dynamics, "renderers": [], "colliders": colliders,
            "bone_transforms": {}, "skeleton": records, "warnings": warnings}


def materials(folder):
    """Bundle materials keyed by Id, with the VRM alpha mode their Blend Mode implies."""
    try:
        data = _read(folder, "materials.json", required=False) or {}
    except BundleError:
        return {}
    found = {}
    for item in data.get("materials") or []:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        found[item["id"]] = {"name": item.get("name") or item["id"], "role": item.get("role"),
                             "shader": item.get("shader") or "", "blend_mode": item.get("blend_mode"),
                             "alpha_mode": BLEND_MODES.get(item.get("blend_mode"))}
    return found


def material_kind(role):
    if role in SKIN_ROLES:
        return "skin"
    if role in EYE_ROLES:
        return "eye"
    if role == "hair":
        return "hair"
    return None


def load_sources(folder):
    """Everything the Blender side needs from a bundle: physics, materials and the manifest."""
    records = skeleton(folder)
    sources = physics_sources(folder, records)
    sources["materials"] = materials(folder)
    sources["bundle"] = info(folder)
    sources["warnings"].extend(sources["bundle"]["warnings"])
    return sources


def gltf_to_blender(vector):
    """glTF is Y-up; Blender is Z-up. KKBP's armature keeps glTF metres."""
    x, y, z = vector
    return (x, -z, y)


def _quat_mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


def _rotate(q, v):
    x, y, z, w = q
    vector = (v[0], v[1], v[2], 0.0)
    conjugate = (-x, -y, -z, w)
    rx, ry, rz, _ = _quat_mul(_quat_mul(q, vector), conjugate)
    return (rx, ry, rz)


def _vec(value, default):
    if isinstance(value, list) and len(value) == len(default) and all(
            isinstance(item, (int, float)) and not isinstance(item, bool) and math.isfinite(item) for item in value):
        return tuple(float(item) for item in value)
    return default


def world_rest(records):
    """Each bone's rest position and rotation in glTF world space, from the parent-relative poses."""
    by_id = {record["name"]: record for record in records}
    cache = {}

    def solve(name, depth=0):
        if name in cache:
            return cache[name]
        record = by_id[name]
        translation = _vec(record.get("translation"), (0.0, 0.0, 0.0))
        rotation = _vec(record.get("rotation"), (0.0, 0.0, 0.0, 1.0))
        scale = _vec(record.get("scale"), (1.0, 1.0, 1.0))
        parent = record.get("parent")
        if parent in by_id and depth < 512:
            p_position, p_rotation, p_scale = solve(parent, depth + 1)
            scaled = tuple(component * factor for component, factor in zip(translation, p_scale))
            offset = _rotate(p_rotation, scaled)
            result = (tuple(a + b for a, b in zip(p_position, offset)), _quat_mul(p_rotation, rotation),
                      tuple(a * b for a, b in zip(p_scale, scale)))
        else:
            result = (translation, rotation, scale)
        cache[name] = result
        return result

    return {name: solve(name)[:2] for name in by_id}


def collider_segment(collider, rest):
    """A collider's sphere/capsule in glTF world space: (start, end, radius); raises ValueError."""
    if collider.get("bound", "outside") != "outside":
        raise ValueError("inside colliders are not supported by VRM")
    bone = collider.get("bone")
    if bone not in rest:
        raise ValueError("target bone is not in the skeleton")
    radius, height = _number(collider.get("radius"), -1.0), _number(collider.get("height"), 0.0)
    if radius <= 0 or height < 0:
        raise ValueError("unsupported collider dimensions")
    position, rotation = rest[bone]
    local_rotation = _vec(collider.get("rotation"), (0.0, 0.0, 0.0, 1.0))
    center = _vec(collider.get("center"), (0.0, 0.0, 0.0))
    axis = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}.get(collider.get("direction"))
    if axis is None:
        raise ValueError("unsupported collider direction")
    frame = _quat_mul(rotation, local_rotation)
    middle = tuple(a + b for a, b in zip(position, _rotate(rotation, center)))
    axis = _rotate(frame, axis)
    half = max(0.0, height * 0.5 - radius)
    start = tuple(m - a * half for m, a in zip(middle, axis))
    end = tuple(m + a * half for m, a in zip(middle, axis))
    return start, end, radius


def source_summary(sources):
    from .physics_sources import source_summary as legacy_summary

    summary = legacy_summary(sources)
    summary["format"] = "bundle"
    return summary
