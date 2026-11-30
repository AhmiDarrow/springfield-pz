# Local legends references and models

Roster is closed. These are the canonical full-body plates for the companion mod. Each plate is one creature or one outfit, flat magenta, three-quarter view, even light. Style anchor is `ref/subject.png`. Later plates were edited from that plate.

Meshes for all ten plates live under `models/<name>/`. The shipped skinned models are `.x` files in `map_bundle/common/media/models_X/Skinned/Legends/`. True-color contact sheet: `models/legends_contact_sheet.png`.

| File | What it is | Notes |
|---|---|---|
| `ref/subject.png` | Subject, the caged alien | Accepted. Thin, pale, grimy, big dull eyes. |
| `ref/graft.png` | Graft, the lab body | Wears a stained hospital gown. A bare figure was rejected by content moderation. Elbows and knees still read as ordinary. |
| `ref/gowrow.png` | Gowrow, the cave lizard | Original plate. Superseded for the mesh by `ref/gowrow_v2.png`. |
| `ref/gowrow_v2.png` | Gowrow v2 | Mesh source. Long scary elongated toothy crocodilian snout, low long cave-lizard body, milky eyes. |
| `ref/howler.png` | Howler | Original plate (wolf muzzle). Superseded for the mesh by `ref/howler_v2.png`. |
| `ref/howler_v2.png` | Howler v2 | Mesh source. Bear-cat: short feline muzzle, cat-like body with bear bulk, thick black fur, glowing red eyes, prominent horns. |
| `ref/kept.png` | The Kept | One bulky scarred creature. |
| `ref/snawfus.png` | Snawfus | White deer, dogwood branches on the head, blue breath, four hooves. |
| `ref/blueman.png` | Ozark Blue Man | Black fur with a blue sheen, hide breechcloth, moccasins, club gripped in the near hand. |
| `ref/ratman.png` | Ratman | Hunched, long arms, matted hair, rat snout. |
| `ref/hazmat.png` | Bunker hazmat | Outfit for a normal zombie, not a new species. |
| `ref/labcoat.png` | Lab coat | Outfit reference on a dress form. More photographic than the creature plates. |

## Rebind (2026-11-14)

The first FBX exports came out huge and crumpled in game, and the log filled with `parentBone is null`. The game skins a worn or animal mesh with the bone offsets stored in the mesh file, so the file has to carry the exact vanilla bind. Those files were bound to a rebuilt copy of the skeleton (mirrored, different bone axes), and their `Bip01_Armature` node was read as a second root bone.

`tools/rebind_legends.py` now writes the shipped models as `.x` files in `map_bundle/common/media/models_X/Skinned/Legends/`. Each one is a vanilla body file (`MaleBody.x`, `FarmPig_BoarBody.x`, `DeerStag.x`) with only the mesh replaced, and skin weights carried over from the vanilla body. Geometry and UVs come from `src_fbx/`. `--preview DIR` poses each one with the vanilla walk or crawl; `models/legends_posed_check.png` is that check.

Changes to the meshes: The Kept, Blue Man and Ratman are scaled to the standard skeleton (a worn body cannot be bigger than its zombie). Ratman's arms and Snawfus's neck are moved to the bind pose. Gowrow is stood upright on the human skeleton so the crawler animation lays it flat. The notes below describe the first export and are kept as history.

## Models (B42.22.2 draft, 2026-11-13)

Humanoids use the vanilla MaleBody Bip01 T-pose bind via a hidden whole-body clothing hook. Howler uses the vanilla boar rig (`Pig_BoarAndSow`) with `scale = 2.0` so it reads bear-sized (~1.9 m long, ~0.89 m tall). Snawfus uses the whitetailed deer stag rig (`Deer_Stag`); dogwood is baked into the head. Gowrow stays on the crawler-zombie Bip01 chassis because the map already spawns it as a Generic01 crawler (`sgfLegend=Gowrow`); a rat-like animal swap would need a map edit.

Textures are 512 RGB PNG (Kept 768), no alpha, no PBR, external to the FBX. In-game weight is FBX + texture.

| Model | Tris | Texture | FBX + tex | Rig | Notes |
|---|---:|---:|---:|---|---|
| Subject | 4209 | 512 / 407 KB | 675 KB | Bip01 (36) | T-pose regen. Continuous ribcage, milder sternum V. |
| Graft | 3861 | 512 / 417 KB | 680 KB | Bip01 (36) | T-pose. Hospital gown. |
| The Kept | 5789 | 768 / 674 KB | 1012 KB | Bip01 (36) | Mesh lifted to T-pose (~3° arm drop). Slight trapezius shelf from the lift. Just over 1 MB because of the 768 texture. Model scale 1.25. |
| Blue Man | 4200 | 512 / 244 KB | 514 KB | Bip01 (36) | Simple wooden club baked to `Bip01_R_Hand`. DressLegends strips the map `Base.WoodenStick`. |
| Ratman | 4062 | 512 / 363 KB | 632 KB | Bip01 (36) | T-pose. Model scale 0.72. |
| Howler | 3986 | 512 / 73 KB | 330 KB | boar (30) | From `howler_v2`. Thick black fur, red eyes, horns, feline head. Model scale 2.0 (bear vs boar). |
| Snawfus | 4247 | 512 / 468 KB | 753 KB | deer (39) | Dogwood baked in. Armature stripped to 39 bones (was a 11.4 MB exploded FBX). |
| Gowrow | 4186 | 512 / 378 KB | 649 KB | crawler Bip01 (36) | From `gowrow_v2`. Long croc snout, milky eyes, low lizard body. Length 1.15. |
| Hazmat | — | 512 / 176 KB | 176 KB | vanilla Hazmat UV | Recolor of `Bob/Kate_Hazmat`, new item `SpringfieldLegends.HazmatSuit`. |
| Lab coat | — | 512 / 119 KB | 119 KB | vanilla JacketLong UV | Recolor of Doctor lab coat, new item `SpringfieldLegends.LabCoat`. |

Meshy Image to 3D this step: 150 credits (10 × 15; Howler and Gowrow regenerated once from the v2 plates, no retries). Cap was 250.

The draft hook is `42/media/lua/server/SpringfieldLegends/DressLegends.lua`. It watches `zed:getModData().sgfLegend` (and animal custom names Howler / Snawfus) set by the existing map script and does not edit SpringfieldMO. HazardSuit / Doctor outfits are retexed even when Local Legends is off, as long as the Springfield map is loaded.

## Lore

The settled backstory for the eight Legends. The News-Leader issues (`tools/make_springfield_papers.py`), the lab report page, the item tooltips (`tools/make_legend_loot.py`) and the map pins (`tools/SpringfieldPrintMedia.lua`) all follow this. Change it here first. Spawn sites are in `tools/SpringfieldLegends.lua`.

The three lab Legends share one source. Ozark Regional Cold Storage, the (fictional) cheese warehouse dug into the old limestone workings on Kearney Street, leases a fenced part of its underground to a federal "Contract Annex". Below the two levels the company admits to is Level 3, the sealed wing (`sgf_lab`, `sgf_cages`, `sgf_sealed`), joined by the z=-3 leg to the Doling quarry shaft and the Albino Farm cellar.

| Legend | Where | Backstory | Papers |
|---|---|---|---|
| Subject | Sealed wing lab, under Kearney Street | "Subject 7". Thin, pale, bald, big dull eyes, in a hospital band (SUBJECT 7 - DO NOT FEED - DO NOT SPEAK TO). Received November 1989 by refrigerated rail car; origin never stated. Moves only when unobserved (between camera frames); repeats voices it hears; its wounds close. Its tissue is what the north farm grafts into patients. | July 17 lead (fired night guard); July 17 secondary (night rail car); July 12 lead hints at the third level |
| The Kept | Sealed wing cage room | "K-1", the first grafting patient (1990). The grafts took too well: it grew to 8-10 ft, scarred and hairless, and lost its mind. Kept chained in the cage room and fed 300 lb of beef shank twice a week from a north-side packing house. Its leg iron is worn through at the seventh link. Enrages when hurt. | July 12 secondary ("Meat by the hundredweight, delivered down") |
| Graft | The Albino Farm, north of town (`sgf_albinolab`) | Patients of Dr. Orrin H. Vey (invented), whose Missouri license the state Board of Registration for the Healing Arts revoked in 1991 over unconsented tissue grafting. He works for the Annex from the cellar of the posted farm the county's teenagers call the Albino Farm (a real Springfield legend: an "underground hospital" with experiments). Graft 3 and 4 walk in hospital gowns, stitched round the head, and knit back together. His surgical roll is what they drop. | July 7 lead (teens on the farm road); July 14 secondary (surgeon's license) |
| Blue Man | Hollows west of Wilson's Creek | The real Blue Man of Spring Creek: first reported by hunter Solomon "Blue Sol" Collins (tracks in snow, Douglas County, early 1865); seen into the 1890s; reported caught by a Douglas County posse in 1911 and loose again; back in the papers 1915 and 1924. Near 8 ft, black hair with a blue sheen, skins, moccasins, a club. A man, not a ghost; keeps to his ground. In 1993 he has moved west of the battlefield. | July 15 lead |
| Ratman | Jordan Creek box culvert under downtown | No documented Springfield tradition; built on the real local belief that the city sits on one big cave, the bottomless well of Water Street, and Jordan Creek boxed in from the late 1920s. Three of them, hunched, 5-7 ft, long arms, rat faces, fast. They hoard shiny things (rings, keys, watches, coins) on dry ledges. | July 10 lead |
| Gowrow | Wet caves and pits: Fantastic Caverns, Sequiota (Fisher's Cave), Winoka, Wilson's Creek, the Doling quarry shaft | The real gowrow: Arkansas Gazette, January 31, 1897 (William Miller's account of a Searcy County posse near Calf Creek shooting a 20 ft tusked, clawed, horned lizard at a bone-filled cave; the Gazette's editor later called it a hoax), and Vance Randolph's "We Always Lie to Strangers" (1951): a breed, hatched from eggs big as beer kegs. Greene County version lies still in cold water until you are close. | July 16 lead; July 13 secondary (Garrett pit); July 8 lead hints |
| Howler | North of town, Fantastic Caverns road, Wilson's Creek | The Ozark Howler of Arkansas/Missouri folklore: bear-sized, black and shaggy, cat-faced, horned, red eyeshine, a cry like an elk and a wolf together. Shy by day, charges at night. | July 9 lead; July 8 secondary |
| Snawfus | Hills west of town | Vance Randolph's Snawfus: a big white deer with flowering boughs for antlers (dogwood here; apple scions and plum trees in other tellings); seeing one is a death omen. In the mod it never flies, flees people, and its call brings the dead. | July 11 lead |

The lab report page (`SGF_LabReport`, print media id `sgf_labreport`) is Subject 7's observation log, Form OBS-4, June 1993, and references the north farm, "Dr. V.", K-1 and Graft 3 and 4. Its last line is the tooltip quote.
