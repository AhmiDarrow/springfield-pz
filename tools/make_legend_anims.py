"""Make the Local Legends' own animations from vanilla zombie clips.

    python tools/make_legend_anims.py                # write clips and anim nodes
    python tools/make_legend_anims.py --preview DIR  # also draw them
    python tools/make_legend_anims.py --dry --preview DIR Ratman

A Legend is a zombie with a whole-body mesh, so it plays zombie
animations. Each clip here is a vanilla clip re-posed: every frame keeps
its motion and gets a stance on top (bend the spine, fold the legs, lower
the hips so the feet stay on the ground). A stance can also move with the
clip (the Gowrow's paddling legs). The result is written as a new .x
animation file plus an AnimSets node that plays it only for zombies whose
`sgfLegend` animation variable holds that Legend's tag (DressLegends.lua
sets it). `m_ConditionPriority` makes the node win over the vanilla ones.

A stance maps bone -> degrees, or (pitch, yaw, roll) degrees, in world
terms, and a bone not listed follows its nearest listed ancestor:
  pitch  about the body's left-right axis; + bends the trunk forward
  yaw    about the vertical axis
  roll   about the front-back axis; + tips a left-side limb outward

States not covered (bite, hit reactions, stagger, turning, getting up)
play the vanilla zombie clips.
"""
from __future__ import annotations

import argparse
import math
import re
import sys
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import legends_preview as lp  # noqa: E402
import xfile  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT / "assets" / "legends" / "map_bundle"
GAME = Path(r"C:\Program Files (x86)\Steam\steamapps\common\ProjectZomboid")
FEET = ("Bip01_L_Foot", "Bip01_R_Foot", "Bip01_L_Toe0", "Bip01_R_Toe0")


def both(bone: str, pitch=0.0, yaw=0.0, roll=0.0) -> dict:
    """The same pose on the left and right bone; yaw and roll mirror."""
    return {f"Bip01_L_{bone}": (pitch, yaw, roll), f"Bip01_R_{bone}": (pitch, -yaw, -roll)}


# ---------------------------------------------------------------- stances

def ratman(phase: float) -> dict:
    """Tight crouch: knees folded up in front, back curled, hands down."""
    s = {"Bip01_Pelvis": 0, "Bip01_Spine": 28, "Bip01_Spine1": 50, "Bip01_Neck": 25, "Bip01_Head": 0}
    s.update(both("Clavicle", 45))
    s.update(both("UpperArm", -5))      # arms hang, so they swing the other way
    s.update(both("Forearm", -55))
    s.update(both("Thigh", -78))        # knees forward
    s.update(both("Calf", 72))
    s.update(both("Foot", 0))
    return s


def ratman_up(phase: float) -> dict:
    """Up off the ground to chase: still hunched, knees bent, arms low."""
    s = {"Bip01_Pelvis": 0, "Bip01_Spine": 18, "Bip01_Spine1": 34, "Bip01_Neck": 14, "Bip01_Head": -6}
    s.update(both("Clavicle", 30))
    s.update(both("UpperArm", 8))
    s.update(both("Forearm", -30))
    s.update(both("Thigh", -24))
    s.update(both("Calf", 20))
    s.update(both("Foot", 0))
    return s


def kept(phase: float) -> dict:
    """Heavy and wide: legs apart, knees soft, arms hanging out from the
    body, and the whole trunk rocking from foot to foot."""
    rock = 7 * math.sin(2 * math.pi * phase)
    s = {"Bip01_Pelvis": (0, 0, rock * 0.5), "Bip01_Spine": (8, 0, rock), "Bip01_Spine1": (16, 0, rock * 1.3),
         "Bip01_Neck": (22, 0, rock * 0.6), "Bip01_Head": (6, 0, 0)}
    s.update(both("Clavicle", 16, roll=6))
    s.update(both("UpperArm", 10, roll=20))
    s.update(both("Forearm", -8, roll=12))
    s.update(both("Thigh", -20, roll=13))
    s.update(both("Calf", 16, roll=6))
    s.update(both("Foot", 0))
    return s


def blueman(phase: float) -> dict:
    """Upright wild man: chest out, shoulders back, arms held away, long legs."""
    s = {"Bip01_Pelvis": 0, "Bip01_Spine": -10, "Bip01_Spine1": -18, "Bip01_Neck": -8, "Bip01_Head": -2}
    s.update(both("Clavicle", -10, roll=4))
    s.update(both("UpperArm", -4, roll=16))
    s.update(both("Forearm", -22, roll=8))
    s.update(both("Thigh", -6, roll=5))
    s.update(both("Calf", 4, roll=2))
    s.update(both("Foot", 0))
    return s


def subject(phase: float) -> dict:
    """Thin and stiff: head craned forward, elbows in, hands held up in front."""
    s = {"Bip01_Pelvis": 0, "Bip01_Spine": 6, "Bip01_Spine1": 14, "Bip01_Neck": 34, "Bip01_Head": 4}
    s.update(both("Clavicle", 14, roll=-4))
    s.update(both("UpperArm", 6, roll=-6))
    s.update(both("Forearm", -70, roll=-4))
    s.update(both("Hand", -40))
    s.update(both("Thigh", -10))
    s.update(both("Calf", 8))
    s.update(both("Foot", 0))
    return s


def graft(phase: float) -> dict:
    """Stitched wrong: one shoulder dropped, head tipped the other way, and
    a hitch through the trunk on every step."""
    hitch = 5 * math.sin(2 * math.pi * phase * 2)
    s = {"Bip01_Pelvis": (0, 0, 4), "Bip01_Spine": (10, 0, 9 + hitch), "Bip01_Spine1": (16, 6, 17 + hitch),
         "Bip01_Neck": (14, 0, 2), "Bip01_Head": (6, -8, -12)}
    s["Bip01_L_Clavicle"] = (22, 0, 26)
    s["Bip01_L_UpperArm"] = (16, 0, 12)
    s["Bip01_L_Forearm"] = (4, 0, 10)
    s["Bip01_R_Clavicle"] = (12, 0, 8)
    s["Bip01_R_UpperArm"] = (-12, 0, -14)
    s["Bip01_R_Forearm"] = (-62, 0, -10)
    s["Bip01_L_Thigh"] = (-6, 0, 8)
    s["Bip01_L_Calf"] = (4, 0, 8)
    s["Bip01_R_Thigh"] = (-16, 0, 0)
    s["Bip01_R_Calf"] = (12, 0, 0)
    s.update({"Bip01_L_Foot": 0, "Bip01_R_Foot": 0})
    return s


def gowrow(phase: float) -> dict:
    """Lizard, belly down: the trunk snakes side to side, the hind legs
    paddle in turn instead of dragging, and the tail (carried by the shin
    bones) sweeps behind. Yaw only: it stays flat to the ground."""
    a = 2 * math.pi * phase
    wave = math.sin(a)
    s = {"Bip01_Pelvis": (0, -7 * wave, 0), "Bip01_Spine": (0, 5 * math.sin(a - 0.6), 0),
         "Bip01_Spine1": (0, 9 * math.sin(a - 1.2), 0), "Bip01_Neck": (0, 4 * math.sin(a - 1.8), 0),
         "Bip01_Head": (0, -3 * wave, 0)}
    s["Bip01_L_Thigh"] = (0, -7 * wave + 26 * math.sin(a), 0)
    s["Bip01_R_Thigh"] = (0, -7 * wave + 26 * math.sin(a), 0)
    tail = 16 * math.sin(a - 2.4)
    s["Bip01_L_Calf"] = (0, tail, 0)
    s["Bip01_R_Calf"] = (0, tail, 0)
    return s


# Each set: tag (the sgfLegend variable), mesh for the preview, stance,
# whether to keep the feet on the ground, and the nodes: (anim set, state,
# node, source clip, speed, extra conditions).
MOVING = [("bMoving", "BOOL", "true")]
WAITING = [("bMoving", "BOOL", "false")]
ON_FRONT = [("FallOnFront", "BOOL", "true")]


def still_nodes(tag: str, idle: str, idle_speed: float):
    return [
        ("zombie", "idle", f"sgf{tag}Idle", idle, idle_speed, []),
        ("zombie", "pathfind", f"sgf{tag}PathWait", idle, idle_speed, WAITING),
        ("zombie", "thump", f"sgf{tag}Thump", "Zombie_DoorBang", 0.8, []),
    ]


def moving_nodes(tag: str, walk: str, lunge: str, walk_speed: float, lunge_speed: float = 0.8):
    return [
        ("zombie", "walktoward", f"sgf{tag}Walk", walk, walk_speed, []),
        ("zombie", "pathfind", f"sgf{tag}Path", walk, walk_speed, MOVING),
        ("zombie", "lunge", f"sgf{tag}Lunge", lunge, lunge_speed, []),
    ]


def walker(tag: str, idle: str, walk: str, lunge: str, walk_speed: float, idle_speed: float = 0.3,
           lunge_speed: float = 0.8):
    return still_nodes(tag, idle, idle_speed) + moving_nodes(tag, walk, lunge, walk_speed, lunge_speed)


# The Kept and the Blue Man walk on the survivor's gait (Bob_*), not the
# zombie shamble: they are living things. Ratman waits in its crouch and
# gets up into a hunched run to chase.
SETS = [
    dict(tag="Ratman", mesh="Ratman", stance=ratman, plant=True,
         nodes=still_nodes("Ratman", "Zombie_Idle", 0.35)),
    dict(tag="Ratman", clip="RatmanUp", mesh="Ratman", stance=ratman_up, plant=True,
         nodes=moving_nodes("Ratman", "Bob_Run", "Bob_Run", 0.8, 0.9)),
    dict(tag="TheKept", mesh="Kept", stance=kept, plant=True,
         nodes=walker("TheKept", "Zombie_Idle", "Bob_WalkSlow", "Bob_Walk", 0.8, 0.2, 1.0)),
    dict(tag="TheKeptRage", mesh="Kept", stance=kept, plant=True,
         nodes=walker("TheKeptRage", "Zombie_Idle", "Bob_Run", "Bob_Run", 0.8, 0.5, 0.9)),
    dict(tag="BlueMan", mesh="BlueMan", stance=blueman, plant=True,
         nodes=walker("BlueMan", "Bob_Idle", "Bob_Walk", "Bob_Run", 1.25, 0.6, 0.85)),
    dict(tag="Subject", mesh="Subject", stance=subject, plant=True,
         nodes=walker("Subject", "Zombie_Idle", "Zombie_Sprint", "Zombie_Sprint", 0.9, 0.12)),
    dict(tag="Graft", mesh="Graft", stance=graft, plant=True,
         nodes=walker("Graft", "Zombie_Idle", "Zombie_Walk2", "Zombie_Lunge", 0.75, 0.3)),
    dict(tag="Gowrow", mesh="Gowrow", stance=gowrow, plant=False, nodes=[
        ("zombie-crawler", "idle", "sgfGowrowIdle", "Zombie_CrawlIdle", 0.3, ON_FRONT),
        ("zombie-crawler", "walktoward", "sgfGowrowCrawl", "Zombie_Crawl", 1.5, []),
        ("zombie-crawler", "pathfind", "sgfGowrowPath", "Zombie_Crawl", 1.5, MOVING),
        ("zombie-crawler", "pathfind", "sgfGowrowPathWait", "Zombie_CrawlIdle", 0.3, WAITING),
    ]),
]
IDLE_STILL = {"Gowrow": 0.25}     # how much of the moving part an idle clip keeps


# ------------------------------------------------------------------ poses

def interp(rows, t):
    times = [r[0] for r in rows]
    i = int(np.searchsorted(times, t, side="right")) - 1
    if i < 0:
        return np.array(rows[0][1])
    if i >= len(rows) - 1:
        return np.array(rows[-1][1])
    a, b = np.array(rows[i][1]), np.array(rows[i + 1][1])
    f = (t - times[i]) / (times[i + 1] - times[i])
    if len(a) == 4 and np.dot(a, b) < 0:
        b = -b
    v = a + (b - a) * f
    return v / np.linalg.norm(v) if len(a) == 4 else v


def sample(frames: dict, anim: dict, t: float) -> dict:
    """Bone -> (rotation 3x3, translation 3), local, row-vector convention."""
    out = {}
    for name, (_parent, base) in frames.items():
        keys = anim.get(name) or {}
        rot = lp.quat_matrix(*interp(keys[0], t)) if 0 in keys else base[:3, :3]
        pos = interp(keys[2], t)[:3] if 2 in keys else base[3, :3]
        out[name] = (np.array(rot), np.array(pos))
    return out


def world_of(frames: dict, local: dict) -> dict:
    world = {}

    def solve(name):
        if name not in world:
            parent = frames[name][0]
            rot, pos = local[name]
            if parent is None:
                world[name] = (rot, pos)
            else:
                prot, ppos = solve(parent)
                world[name] = (rot @ prot, pos @ prot + ppos)
        return world[name]

    for name in frames:
        solve(name)
    return world


def _triple(v):
    return (float(v), 0.0, 0.0) if isinstance(v, (int, float)) else tuple(float(x) for x in v)


def delta_matrix(value, signs) -> np.ndarray:
    pitch, yaw, roll = _triple(value)
    r = (Rotation.from_rotvec([math.radians(pitch) * signs[0], 0, 0])
         * Rotation.from_rotvec([0, math.radians(yaw) * signs[1], 0])
         * Rotation.from_rotvec([0, 0, math.radians(roll) * signs[2]]))
    return r.as_matrix().T


def restance(frames: dict, local: dict, stance: dict, signs, plant: bool) -> dict:
    world = world_of(frames, local)

    def delta(name):
        while name is not None:
            if name in stance:
                return stance[name]
            name = frames[name][0]
        return 0.0

    new_rot = {name: world[name][0] @ delta_matrix(delta(name), signs) for name in frames}
    new_local = {}
    for name, (parent, _base) in frames.items():
        rot = new_rot[name] if parent is None else new_rot[name] @ np.linalg.inv(new_rot[parent])
        new_local[name] = (rot, local[name][1].copy())
    if plant:
        # put the lower foot back at the height it had, and the feet back
        # under the body
        after = world_of(frames, new_local)
        shift = np.array([
            np.mean([world[f][1][0] for f in FEET]) - np.mean([after[f][1][0] for f in FEET]),
            min(world[f][1][1] for f in FEET) - min(after[f][1][1] for f in FEET),
            np.mean([world[f][1][2] for f in FEET]) - np.mean([after[f][1][2] for f in FEET])])
        root = "Bip01"
        prot = after[frames[root][0]][0]
        rot, pos = new_local[root]
        new_local[root] = (rot, pos + shift @ np.linalg.inv(prot))
    return new_local


def matrices(frames: dict, local: dict) -> dict:
    out = {}
    for name, (rot, pos) in world_of(frames, local).items():
        m = np.eye(4)
        m[:3, :3] = rot
        m[3, :3] = pos
        out[name] = m
    return out


def clip_signs(frames: dict, local: dict) -> tuple:
    """Rotation senses for this clip, worked out on its first frame:
    pitch + carries the head toward the toes' side, roll + carries the left
    foot outward. Yaw is used for sways only, so its sense is left as is."""
    world = world_of(frames, local)
    toes = np.mean([world[f][1][2] for f in ("Bip01_L_Toe0", "Bip01_R_Toe0")])
    heels = np.mean([world[f][1][2] for f in ("Bip01_L_Foot", "Bip01_R_Foot")])
    front = np.sign(toes - heels) or 1.0
    side = np.sign(world["Bip01_L_Thigh"][1][0] - world["Bip01_R_Thigh"][1][0]) or 1.0
    signs = [1.0, 1.0, 1.0]
    for sign in (1.0, -1.0):
        w = world_of(frames, restance(frames, local, {"Bip01_Spine": 30}, (sign, 1, 1), False))
        if np.sign(w["Bip01_Head"][1][2] - world["Bip01_Head"][1][2]) == front:
            signs[0] = sign
        w = world_of(frames, restance(frames, local, {"Bip01_L_Thigh": (0, 0, 30)}, (1, 1, sign), False))
        if np.sign(w["Bip01_L_Foot"][1][0] - world["Bip01_L_Foot"][1][0]) == side:
            signs[2] = sign
    return tuple(signs)


def quat_text(rot: np.ndarray) -> str:
    x, y, z, w = Rotation.from_matrix(rot).as_quat()
    return f"{w:.6f},{x:.6f},{y:.6f},{z:.6f}"


def build_clip(source: Path, new_name: str, stance, signs, plant: bool, still: float):
    text = open(source, encoding="latin-1").read()
    frames = xfile._frames(text)
    sets = lp.animations(text)
    set_name, anim = next(iter(sets.items()))
    times = sorted({r[0] for keys in anim.values() for rows in keys.values() for r in rows})
    span = (times[-1] - times[0]) or 1.0
    if signs is None:
        signs = clip_signs(frames, sample(frames, anim, times[0]))
    rest = stance(0.0)
    poses = []
    for t in times:
        st = stance((t - times[0]) / span)
        if still < 1.0:
            st = {k: tuple(np.array(_triple(rest[k])) + (np.array(_triple(v)) - np.array(_triple(rest[k]))) * still)
                  for k, v in st.items()}
        poses.append(restance(frames, sample(frames, anim, t), st, signs, plant))
    blocks = []
    for name in frames:
        if name not in anim:
            continue
        rk = ",\n".join(f"   {int(t)};4;{quat_text(p[name][0])};;" for t, p in zip(times, poses))
        sk = ",\n".join(f"   {int(t)};3;1.000000,1.000000,1.000000;;" for t in (times[0], times[-1]))
        tk = ",\n".join(f"   {int(t)};3;{p[name][1][0]:.6f},{p[name][1][1]:.6f},{p[name][1][2]:.6f};;"
                        for t, p in zip(times, poses))
        blocks.append("\n".join([
            " Animation {", "  ", f"  {{ {name} }}", "",
            "  AnimationKey R {", "   0;", f"   {len(times)};", rk + ";", "  }", "",
            "  AnimationKey S {", "   1;", "   2;", sk + ";", "  }", "",
            "  AnimationKey T {", "   2;", f"   {len(times)};", tk + ";", "  }", " }"]))
    m = re.search(r"\bAnimationSet\s+" + re.escape(set_name) + r"\s*\{", text)
    end = xfile._block_end(text, m.end() - 1)
    new_text = text[:m.start()] + f"AnimationSet {new_name} {{\n" + "\n\n".join(blocks) + "\n}\n" + text[end:]
    return new_text, frames, times, poses, signs


def node_xml(node: str, clip: str, tag: str, speed: float, state: str, extra) -> str:
    steps = ""
    if state in ("walktoward", "lunge") or (state == "pathfind" and not node.endswith("Wait")):
        steps = "".join(f'''
	<m_Events>
		<m_EventName>Footstep</m_EventName>
		<m_TimePc>{pc}</m_TimePc>
		<m_ParameterValue>walk</m_ParameterValue>
	</m_Events>''' for pc in (0.15, 0.6))
    conds = "".join(f'''
	<m_Conditions>
		<m_Name>{n}</m_Name>
		<m_Type>{t}</m_Type>
		<m_Value>{v}</m_Value>
	</m_Conditions>''' for n, t, v in [("sgfLegend", "STRING", tag)] + list(extra))
    return f'''<?xml version="1.0" encoding="utf-8"?>
<animNode>
	<m_Name>{node}</m_Name>
	<m_AnimName>{clip}</m_AnimName>
	<m_BlendTime>0.35</m_BlendTime>
	<m_SpeedScale>{speed:.2f}</m_SpeedScale>
	<m_ConditionPriority>10</m_ConditionPriority>
	<m_randomAdvanceFraction>0.25</m_randomAdvanceFraction>{conds}{steps}
</animNode>
'''


def preview(mesh: str, clip: str, frames, times, poses, out_dir: Path, built: dict) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import rebind_legends as rl

    if mesh not in built:
        built[mesh] = rl.build(mesh, GAME)
    r = built[mesh]
    tpl = r["template"]
    offsets = {b.name: b.offset for b in tpl.bones}
    tex = lp.texture_for(r["name"])
    picks = [poses[int(f * (len(poses) - 1))] for f in (0.0, 0.25, 0.5, 0.75)]
    yaws = (35, 90) if mesh != "Gowrow" else (35, 0)
    fig, axes = plt.subplots(2, len(picks), figsize=(4.2 * len(picks), 9), squeeze=False)
    for c, p in enumerate(picks):
        posed = lp.skin(r["verts"], r["names"], r["weights"], offsets, matrices(frames, p))
        if mesh == "Gowrow":      # second row from above: swap up and depth
            top = posed[:, [0, 2, 1]]
            lp.draw(axes[0][c], posed, r["tris"], r["uvs"], tex, math.radians(35), f"{clip} {c * 25}%")
            lp.draw(axes[1][c], top, r["tris"], r["uvs"], tex, 0.0, "from above")
        else:
            lp.draw(axes[0][c], posed, r["tris"], r["uvs"], tex, math.radians(yaws[0]), f"{clip} {c * 25}%")
            lp.draw(axes[1][c], posed, r["tris"], r["uvs"], tex, math.radians(yaws[1]), "side")
    fig.tight_layout()
    out_dir.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_dir / f"{clip}.png", dpi=60, facecolor="#2b2b30")
    plt.close(fig)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--game", type=Path, default=GAME)
    ap.add_argument("--preview", type=Path)
    ap.add_argument("--dry", action="store_true", help="build and preview, write nothing")
    ap.add_argument("tags", nargs="*", help="tags to build (default: all)")
    args = ap.parse_args(argv)
    anims = BUNDLE / "common" / "media" / "anims_X" / "Legends"
    sets_dir = BUNDLE / "42" / "media" / "AnimSets"
    sources = {}
    for folder in ("Zombie", "Bob"):
        sources.update({p.stem.lower(): p for p in (args.game / "media" / "anims_X" / folder).iterdir()})
    # one set of rotation senses for everything, from a standing clip
    _t, _f, _tm, _p, signs = build_clip(sources["zombie_idle"], "probe", lambda ph: {}, None, False, 1.0)
    built: dict = {}
    for spec in SETS:
        if args.tags and spec["tag"] not in args.tags:
            continue
        done = set()
        base = spec.get("clip") or spec["tag"].replace("Rage", "")
        for animset, state, node, source, speed, extra in spec["nodes"]:
            clip = f"SGF_{base}_{source.replace('Zombie_', '').replace('Bob_', '')}"
            if clip not in done:
                done.add(clip)
                still = IDLE_STILL.get(spec["tag"], 1.0) if "Idle" in source else 1.0
                text, frames, times, poses, _s = build_clip(sources[source.lower()], clip, spec["stance"], signs,
                                                            spec["plant"], still)
                if not args.dry:
                    anims.mkdir(parents=True, exist_ok=True)
                    (anims / f"{clip}.X").write_text(text, encoding="latin-1", newline="\n")
                if args.preview:
                    preview(spec["mesh"], clip, frames, times, poses, args.preview, built)
            if not args.dry:
                folder = sets_dir / animset / state
                folder.mkdir(parents=True, exist_ok=True)
                (folder / f"{node}.xml").write_text(node_xml(node, clip, spec["tag"], speed, state, extra),
                                                    encoding="utf-8", newline="\n")
        print(f"{spec['tag']}: {len(spec['nodes'])} nodes, clips {', '.join(sorted(done))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
