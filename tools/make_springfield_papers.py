"""Write the Springfield print-media translations: News-Leader issues, fliers, lab report.

    python tools/make_springfield_papers.py            # write tools/translate/EN/Print_Media.json + Print_Text.json
    python tools/make_springfield_papers.py --preview  # also render previews to output/papers/preview/

The game is July 1993. The daily paper was the Springfield News-Leader.
Ozark Empire Fair that year ran July 30 through August 8 under the theme
"Ham It Up at the Fair!" Southwest Missouri State University was still SMSU.

Layouts follow the vanilla papers (Print_Media_KnoxKnews_*, KentuckyHerald_*):
a stack of five rotated sheets, a wrinkle or stain overlay, the nameplate,
the date line, a lead story with a photo and caption, two secondary stories
in ruled columns, and the vanilla page-shade gradient on top. The words are
typeset in AhmiPrint onto a transparent ink layer (assets/papers/ship/Ink_*.png,
written by this script) because the game's thin SDF fonts were not legible at
newspaper sizes. Body copy is cut with a "continued" line where the column
ends, as the vanilla papers do.
The full stories are in Print_Text.json (the reader's text view).

Every one of the eight Local Legends is the lead or a headed secondary
story in at least one issue; see assets/legends/MANIFEST.md "Lore".

The mod is updated from tools/translate/EN by tools/sync_mod.py, not here.
Textures: assets/papers/ship/*.png (tools/make_paper_art.py) are shipped to
media/textures/printMedia/Springfield/.
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import print_media as pm  # noqa: E402

OUT = ROOT / "translate" / "EN"
TEX = "media/textures/printMedia/Springfield/"
VAN = "media/textures/printMedia/NewspaperPics/"

# ---------------------------------------------------------------- the issues
# lead: first paragraph opens with the dateline. Each secondary is
# (headline, [paragraphs]). Headlines use "^" for a forced line break.

ISSUES = [
    {
        "key": "Fair", "day": 6, "photo": "fair", "no": 187,
        "weather": "Hot and humid. High 94, low 73. A chance of evening storms.",
        "headline": "Ham It Up at the Fair, July 30",
        "deck": "Grandstand list is out; 4-H entries closed",
        "caption": "A 4-H exhibitor walks her entry through the swine barn on the fairgrounds Monday.",
        "lead": [
            "SPRINGFIELD - The Ozark Empire Fair opens Friday, July 30, and runs through Sunday, August 8, at the fairgrounds up by the zoo. This year's theme, printed right on the premium list, is Ham It Up at the Fair.",
            "Grandstand names already on the board include Marty Stuart, Aaron Tippin, Riders in the Sky, Carman, Doug Stone, and a couple of the Three Dog Night fellows. Reserved seats have been going fast since the June ads. If you want shade, bring it. The News-Leader's own clips from the grounds say the stock is fine and the people are already sunburned.",
            "4-H deadlines have passed. If your pig is not entered, your pig is a spectator. Buses from the Square still get you closer than a fight for a parking spot on Grant.",
            "The fair office would like it known that the restrooms were remodeled. There are a lot of them. Use them, not the creek.",
        ],
        "side": [
            ("Red Cross collects^for river towns", [
                "SPRINGFIELD - The Greene County chapter of the American Red Cross is taking bottled water, bleach, mops and work gloves for the towns along the Missouri and Mississippi, where the river has been over the levees for weeks.",
                "Drop-offs are at the chapter office and at several churches. Cash is still the most useful thing, a volunteer said, because cash does not need a truck.",
            ]),
            ("Heat sends shoppers^indoors at the mall", [
                "SPRINGFIELD - Batterfield Mall reported its busiest weekday afternoon since Christmas, and management credits the weather.",
                "Mall walkers have moved their start time to seven in the morning. The fountain is not a pool, a security officer said, and he has said it more than once this week.",
            ]),
        ],
    },
    {
        "key": "Graft", "day": 7, "photo": "graft", "no": 188,
        "weather": "Partly cloudy, muggy. High 93, low 72.",
        "headline": "Gowns on the Albino Farm road",
        "deck": "Two teenagers say men in hospital gowns walked the posted farm north of town; deputies find a chained gate",
        "caption": "A deputy checks the chained gate on the farm road north of Springfield late Monday.",
        "lead": [
            "NORTH GREENE COUNTY - Two north-side teenagers drove out Monday night to the property every high school in the county calls the Albino Farm. They came back at a speed the sheriff's office has noted, and they called it in themselves, which the office has also noted.",
            "They said that past the gate, in the headlights, two men were walking down the farm road toward them. Both wore hospital gowns. Both were bald. One had a seam of stitches running all the way around his head, the boys said, like the stitching on a baseball. The men walked slowly and did not answer when called to. One fell in the gravel and got back up without using his hands.",
            "Deputies found the gate chained and padlocked and the house dark. No one answered. The property is posted, and the deputies wrote the boys up for trespass, which the boys said was worth it. Neither St. John's nor Cox reports a patient missing. The Federal Medical Center on Sunshine says all of its people are where they belong.",
            "The farm has been a dare for as long as there have been cars and Friday nights. The stories change with every class. The oldest ones have a family no one saw in daylight. The newer ones, the ones the boys grew up on, put a hospital under the ground out there, and doctors who did work no hospital would sign for.",
            "The sheriff's office would like it known that there is no hospital under any farm in Greene County. It would also like the road left alone after dark. Those are two separate requests.",
        ],
        "side": [
            ("Summer readers^fill the library", [
                "SPRINGFIELD - The Springfield-Greene County Library's summer reading club has handed out more prize coupons by the first week of July than it did all of last summer.",
                "Librarians credit the air conditioning as much as the books. The children's desk asks parents to collect their readers by closing time.",
            ]),
            ("Lake levels hold^at Fellows, McDaniel", [
                "SPRINGFIELD - City Utilities says the city's lakes are full and the water supply is in no danger, whatever the river towns are going through to the north.",
                "Boaters are asked to mind the no-wake buoys. Swimmers are asked to remember these are drinking-water lakes.",
            ]),
        ],
    },
    {
        "key": "Caverns", "day": 8, "photo": "caverns", "no": 189,
        "weather": "Sunny and hot. High 95, low 74. Heat index near 105.",
        "headline": "Sixty degrees, every day of the year",
        "deck": "Fantastic Caverns runs the jeep tour on the hour while the county cooks",
        "caption": "A jeep-drawn tram carries visitors into Fantastic Caverns north of the city Wednesday.",
        "lead": [
            "FANTASTIC CAVERNS - The jeep was full by ten, which is how you know Greene County has given up on the outdoors. Fantastic Caverns, the drive-through cave north of town, is the only place this week where a person can sit down and stop sweating on purpose.",
            "The rock stays about sixty degrees. The tour is the same one families have taken for years: lights, a guide, a road that should not be underground and is. The guides still tell it the way it goes: a farmer's dog found the hole in 1862, and the first people to go all the way in, five years later, were twelve women from a Springfield athletic club who signed their names on the wall.",
            "Children ask where the bottom is. The honest answer is that the bottom is a story you tell later, in the gift shop, where it is still sixty degrees and the fudge is not.",
            "No one on the crew has seen anything in the side passages but mud and a lunch bag from 1987. They would like that written down. Consider it written down. A guide did say the back water has been stirred some mornings before the first tour, and that it is probably the spring. He said probably twice.",
        ],
        "side": [
            ("Night howl on^the Caverns road", [
                "NORTH OF TOWN - A dairy farmer off the Caverns road lost two calves this week and heard what took them. He said it started like an elk bugling and finished like a wolf.",
                "A conservation agent said coyotes. The farmer's father, who is ninety, said Howler, and described a black thing the size of a bear with a cat's face and horns, and eyes that shine red in a light. The agent wrote down coyotes.",
            ]),
            ("Zoo hoses down^the elephants", [
                "SPRINGFIELD - Keepers at Dickerson Park Zoo are giving the elephants a hose-down twice a day in the heat, and a crowd has started to gather for it.",
                "The elephants are said to enjoy it. The keepers are said to enjoy it more.",
            ]),
        ],
    },
    {
        "key": "Howler", "day": 9, "photo": "howler", "no": 190,
        "weather": "Clear and hot. High 96, low 75.",
        "headline": "Sheriff says it is a dog",
        "deck": "Battlefield neighbor reports a howl, a heavy tread, and a fence pushed flat",
        "caption": "A Greene County deputy points to the ridge where a caller says the animal crossed.",
        "lead": [
            "WILSON'S CREEK - The call came in before the light. A man who lives on the Republic side of the national battlefield told the dispatcher something had walked the fence and made a noise he did not have a name for. He has hunted that timber since he was fifteen. He was specific about the feet. Four of them. Heavy.",
            "In the morning forty feet of his fence was down, pushed flat, not cut. In the soft ground by the creek there were prints as wide as his hand with the fingers spread, and the claws showed.",
            "The Greene County sheriff's office said it was a dog. Asked which dog, a deputy said the kind that howls when a screen door slams, and that the park is full of screen doors if you count history as a door.",
            "Up the Ozarks, the older people have a name for a thing that hollers like an elk and a wolf at once and leaves a track like that: the Howler. The tellings give it a bear's size, a cat's head, horns, and eyes that throw back a flashlight red. Most of the people who say the name are smiling when they say it. The man on the phone was not.",
            "The park staff would like visitors to stay on the paths. The anniversary of the battle is August 10. Until then the ridge is grass, cedars, and whatever the sheriff has decided not to file. The man said he will not call again. He said the second call never sounds as sane as the first.",
        ],
        "side": [
            ("Re-enactors to camp^for the anniversary", [
                "WILSON'S CREEK - Living-history units from three states have asked for camp space on the battlefield for the weekend before August 10, the 132nd anniversary of the fight in which General Nathaniel Lyon was killed on Bloody Hill.",
                "Park staff remind campers that the cannon fire is blank and the ticks are not.",
            ]),
            ("James River^fishing report", [
                "GREENE COUNTY - Smallmouth are holding deep in the heat. Goggle-eye are biting early and late below the low-water bridges.",
                "Floaters are asked to pack out their cans. The river has enough to carry this summer.",
            ]),
        ],
    },
    {
        "key": "Creek", "day": 10, "photo": "creek", "no": 191,
        "weather": "Hazy and hot. High 95, low 74.",
        "headline": "A cart, two tires, and a rumor",
        "deck": "Culvert crew clears the Jordan Creek boxes and finds a ledge somebody has been keeping tidy",
        "caption": "A city crew hauls a shopping cart and tires out of the Jordan Creek culvert Friday.",
        "lead": [
            "SPRINGFIELD - Jordan Creek has been in a box since the voters put it there in the late twenties, which is a long time for a creek to hold a grudge. The culvert runs under the downtown streets toward Wilson Creek. Every few summers the city sends a crew in to remind it that it is drainage.",
            "This week's haul was a shopping cart, two tires, a license plate from a county we will not embarrass, and a smell the foreman described as traditional. He also described, because the reporter asked, a noise like claws on concrete. He said it was a possum. He said possums are union now and they file grievances.",
            "He did not have a possum for the other thing. On a dry ledge a long way in, past the last storm grate, the crew found a row of small shiny things set out in a line: three rings, a wristwatch, a church key, a ring of house keys, and a stack of quarters, all of it wiped clean. Nobody on the crew put it there. Nobody took it.",
            "Children on the Square have a richer version. They say there are three of them, bent over, with arms too long and faces drawn out like a rat's, and that they move fast when they want to. Springfield has always half believed it sits on one big cave, ever since the first wells went down and did not stop, and the old story of the bottomless well on Water Street. The rumor needs the cave. It has one.",
            "The News-Leader does not print a face it has not seen. We will print the foreman. He wants the grate left alone. The creek is doing a job.",
        ],
        "side": [
            ("Water Street wants^the box left shut", [
                "SPRINGFIELD - Business owners along Water Street told a city committee they would rather the creek stay under the street, thank you, after a consultant floated the idea of opening a stretch of it to daylight someday.",
                "The committee thanked everyone and took no action, which is also a tradition.",
            ]),
            ("Farmers market^moves to mornings", [
                "SPRINGFIELD - Growers at the Saturday market say tomatoes are early, sweet corn is late, and the heat has moved the whole market to dawn.",
                "Bring a bag. Bring change. Be done by ten.",
            ]),
        ],
    },
    {
        "key": "Snawfus", "day": 11, "photo": "snawfus", "no": 192, "sunday": True,
        "weather": "Mostly sunny. High 94, low 72.",
        "headline": "The white deer is back, on the ground",
        "deck": "Two kids and a mail carrier see a white buck with blossoms where the rack should be",
        "caption": "A rural carrier and two young witnesses point to the tree line west of town.",
        "lead": [
            "WEST GREENE COUNTY - It crossed a gravel road in the hills west of town and three people who do not share a telephone saw it. White. Tall through the chest. Where a rack should be, they all said branches, and the branches had blooms on them like dogwood that forgot the month.",
            "The conservation man says a white deer is a deer with a coat, and a coat is not a legend. He is probably right about the coat. He was not on the road.",
            "The folklorist Vance Randolph wrote the Snawfus down from Ozark talkers years ago: a big white deer with flowering boughs for antlers. One teller had an orchard man graft apple scions onto a captured one. Another had a hunter shoot a white buck in the head and hear later of one walking around with a plum tree growing out of it. The old telling gives it wings and a leap into the tops of trees. Every telling agrees that seeing one is a warning.",
            "The aunt who phoned the newsroom said to leave the wings out. She said it stays on the ground, it runs from people, and if you corner it you learn what a hoof is for. She said when it calls, the dead take an interest. She would not explain the last part. She said July is hot enough.",
            "The mail carrier just wants his route left out of the paper. Too late for that. The deer, if it reads, already knows.",
        ],
        "side": [
            ("Churches load flood^buckets for the north", [
                "SPRINGFIELD - Congregations across the city spent Saturday filling five-gallon buckets with bleach, sponges, gloves and scrub brushes for families going home to houses the river sat in.",
                "A truck leaves Monday. Organizers say they could use more buckets with lids.",
            ]),
            ("Branson traffic backs^up on Highway 65", [
                "OZARK - Weekend traffic headed for the Branson shows backed up south of Ozark Saturday, and the Highway Patrol says to expect more of the same all summer.",
                "Leave early, carry water, and do not count on getting a dinner table after the eight o'clock show.",
            ]),
        ],
    },
    {
        "key": "Cheese", "day": 12, "photo": "cheese", "no": 193,
        "weather": "Hot, a chance of afternoon storms. High 92, low 73.",
        "headline": "The night shift is forklifts",
        "deck": "Kearney Street warehouse manager wants the rumors to clock out",
        "caption": "Pallets move through the underground cold-storage rooms off Kearney Street.",
        "lead": [
            "SPRINGFIELD - There is a cheese warehouse on Kearney Street, Ozark Regional Cold Storage, dug back into the old limestone workings north of the fair traffic, and it has a night shift. That is the whole public story. The manager invited the News-Leader to look at a clipboard so the other story would dry up.",
            "The other story, told by people who have never held the clipboard, involves a door that is not on the tour, a third level under the two the company admits to, and a government that likes its secrets refrigerated. The manager laughed at the correct volume. He said any door in his building opens on cheddar or on a man who wants to go home.",
            "Asked about the part of the building with its own fence and its own guard, he said that is leased space under a federal storage contract and he does not have the key. He said this the way a man says the weather.",
            "He asked that his name be left off the piece. The clipboard had his name on it. We left the name off and kept the clipboard. The cheese, for the record, smelled like cheese. The reporter is not a scientist.",
        ],
        "side": [
            ("Meat by the hundred-^weight, delivered down", [
                "SPRINGFIELD - A driver for a north-side packing house says his firm has a standing order: three hundred pounds of beef shank, twice a week, to the Kearney Street dock, on a purchase order stamped Contract Annex and signed by no one he has met.",
                "He takes it down on the freight lift and leaves it at a steel door. Last week, he said, he heard a chain drag across concrete on the other side, and something breathe that was too big for the room. The warehouse says the meat is for the employee lunchroom.",
            ]),
            ("City Utilities asks^for easy evenings", [
                "SPRINGFIELD - City Utilities set a new summer peak for electric use last week and asks customers to put off laundry and dishwashing until after nine at night.",
                "Set the thermostat at 78, the utility says. Nobody has to like it.",
            ]),
        ],
    },
    {
        "key": "Doling", "day": 13, "photo": "doling", "no": 194,
        "weather": "Sunny, a little less humid. High 91, low 70.",
        "headline": "The quarry fence is not a suggestion",
        "deck": "Doling Park is open for the heat; the old pit next door is not",
        "caption": "Swimmers cool off at Doling Park; the fenced quarry wall rises behind them.",
        "lead": [
            "SPRINGFIELD - Doling Park is doing what it was built to do, which is give the north side somewhere to be wet on purpose. The lake is posted. The lifeguard chair is occupied. The ice cream is the same ice cream as last July and this is a comfort.",
            "The quarry beside the park is a different kind of wet. The Garrett pit has been a hole, a rumor, and a fence for longer than the current sign. The new sign says stay out. A parks worker said the north bank looks dry and is not an invitation. Asked what is at the bottom, he said water, rock, and somebody else's bad idea.",
            "An older bad idea, repeated every summer, is that the pit connects to the workings under the city. The parks department does not maintain workings. They maintain a fence. Climb it and you are not a spelunker. You are a phone call.",
        ],
        "side": [
            ("Something long^in the Garrett pit", [
                "SPRINGFIELD - Two men fishing the quarry from the wrong side of the fence at dusk say a log came across the water against the wind, showed a long jaw and a row of points down its back, and went under without a ripple.",
                "A parks worker said gar, which grow big in Missouri. The men said gar do not have feet. The fence is staying.",
            ]),
            ("SMSU summer session^winds down", [
                "SPRINGFIELD - Southwest Missouri State's second summer session ends this month, and the campus is about as quiet as it gets.",
                "Football players report for fall camp in August. Parking enforcement never left.",
            ]),
        ],
    },
    {
        "key": "Route", "day": 14, "photo": "route", "no": 195,
        "weather": "Clear. High 93, low 72.",
        "headline": "Cruise the Square, then go north",
        "deck": "Saturday's Route 66 cruise meets at the stage; Commercial Street stays open late",
        "caption": "Classic cars line up around Park Central Square for a Saturday night cruise.",
        "lead": [
            "SPRINGFIELD - Park Central Square belongs to the cars on Saturday night and to the pigeons the rest of the week. The Route 66 cruise lines up by the stage. Radios argue. Somebody's uncle explains the alignment of the route as if he poured it.",
            "He is allowed. The number was settled here: in the spring of 1926 the highway men meeting in Springfield sent the telegram that asked for 66, and the town has called itself the birthplace ever since.",
            "When the Square has had enough chrome, Commercial Street is the older downtown and it knows it. Shops stay open late on cruise night. Not all of them sell anything a person needs. That is not the point of a Saturday.",
            "The Shrine Mosque is lit. If you only remember one fact from the Abou Ben Adhem temple, remember that the marquee tells the truth and the parking lot does not. Come early or walk from the Square. It is not far. In July it only feels far.",
        ],
        "side": [
            ("Board: surgeon's^license gone, and so is he", [
                "JEFFERSON CITY - The state Board of Registration for the Healing Arts says it has been unable to deliver notice to Dr. Orrin H. Vey, whose license it revoked in 1991 over what the order calls unapproved tissue grafting on patients without consent.",
                "Its letters to a rural route north of Springfield come back unopened. The board asks anyone who knows where he practices to call. It does not expect him to have stopped.",
            ]),
            ("Square merchants want^the benches back", [
                "SPRINGFIELD - Shop owners on Park Central Square asked the city to return the benches it took out last year, saying the customers who sat on them were the customers.",
                "The city says it will study it. The pigeons have no position.",
            ]),
        ],
    },
    {
        "key": "Blue", "day": 15, "photo": "blue", "no": 196,
        "weather": "Partly cloudy. High 92, low 71.",
        "headline": "The Blue Man was never caught",
        "deck": "A footprint west of the battlefield sends old men back to an old story",
        "caption": "A farmer west of Wilson's Creek shows the print he found by the creek Tuesday.",
        "lead": [
            "WEST OF WILSON'S CREEK - A farmer in the hollows west of the battlefield found one bare footprint in the creek mud Tuesday, long as a boot and a half and pressed in deep. His neighbor, who is eighty-one, looked at it once and said Blue Man, and went home.",
            "The first teller was a hunter named Solomon Collins, called Blue Sol, who found tracks in the snow along Spring Creek in Douglas County at the start of 1865. What he described, and what the Springfield papers kept printing for sixty years, was a man. Not a ghost. A man near eight feet, with black curly hair that read deep blue in the sun, skins for clothes, moccasins, and a club as long as a fence rail.",
            "He was seen on and off into the 1890s and took sheep, hogs, and dogs. In 1911 the papers had him caught by a Douglas County posse. By the next report he was loose. He was back in print in 1915, and the Springfield Leader ran him again in 1924, seen between Tater Hill and Blue Buck.",
            "Later versions dye him blue on purpose or give him a height that would not fit a barn. The file does not. He threw rocks. He kept to his own ground and did not follow a man far off it. He could be killed, which is the detail the ghost stories leave out, and the detail that matters. Nobody got the chance.",
            "The farmer has put up a sign at his creek: No Hunting. He said it is for the hunters.",
        ],
        "side": [
            ("Spraying starts for^north-side mosquitoes", [
                "SPRINGFIELD - The health department's truck starts fogging north-side neighborhoods after dark this week. A wet spring left standing water in every ditch and tire.",
                "Empty the birdbath. Turn over the wheelbarrow. Close the windows when the truck comes by.",
            ]),
            ("Library adds^Ozarks folklore shelf", [
                "SPRINGFIELD - The library's local history room has added a shelf of Ozarks folklore, including the Vance Randolph collections, after what a librarian called an unusual run of requests this month.",
                "She declined to say what the requests were about. She said several were from deputies.",
            ]),
        ],
    },
    {
        "key": "Sequiota", "day": 16, "photo": "sequiota", "no": 197,
        "weather": "Storms likely late. High 90, low 71.",
        "headline": "Scrape marks at Fisher's Cave",
        "deck": "Parks worker finds a long trail under the grate; old-timers say Gowrow",
        "caption": "A parks worker checks the marks below the grate at Sequiota Park's cave Thursday.",
        "lead": [
            "SEQUIOTA PARK - The spring is running and the cave at the back of the water is the same cave it was when people still called it Fisher's. Thursday morning a parks worker found the mud under the grate scraped in a trail as wide as a car door, from the water to the bars and back, with a smell he said he would not describe in a family paper.",
            "Parks says a grate is for bats and for people who confuse a park with a mine. The marks were raked out by noon.",
            "The oldest people in the park had a word for it before the reporter asked. Gowrow. The name came into print in the Arkansas Gazette in January 1897, when a traveler named William Miller told of a posse in Searcy County, near Calf Creek, tracking a livestock killer to a cave full of bones and shooting it as it came up out of the water: twenty feet long, two tusks, webbed and clawed feet, a row of horns down the back. The Gazette's own editor later called it a fake.",
            "The folklorist Vance Randolph collected the gowrow as a breed, not a single animal, with young that hatch from eggs as big as beer kegs. The Greene County version keeps to the wet caves. It lies still in the cold water and does not move for anybody until you are close. Closer than you think.",
            "The News-Leader recommends the spring, the shade, and a short memory. If you fish below the cave, fish in daylight.",
        ],
        "side": [
            ("When Sequiota^raised fish", [
                "SPRINGFIELD - Before it was a park, Sequiota was a state fish hatchery, and the ponds below the spring raised bass and sunfish for Missouri streams.",
                "The ponds are quieter now. The spring has not noticed the difference.",
            ]),
            ("Fair premium books^at the courthouse", [
                "SPRINGFIELD - Premium books for the Ozark Empire Fair are available at the extension office and at the fair office. Open-class entries close next week.",
                "Quilts, pies and pickles are judged early. The pies are judged first, for reasons the judges will not discuss.",
            ]),
        ],
    },
    {
        "key": "Subject", "day": 17, "photo": "subject", "no": 198,
        "weather": "Clearing and cooler. High 88, low 68.",
        "headline": "It only moved when I looked away",
        "deck": "Fired night guard at the Kearney warehouse talks about the third level",
        "caption": "The loading dock and rail spur at the Kearney Street cold-storage entrance, after dark.",
        "lead": [
            "SPRINGFIELD - A man who worked the gate on the third shift at Ozark Regional Cold Storage, the cheese warehouse on Kearney, came to the newsroom Friday with his last paycheck and a story. The company says it let him go for sleeping on duty. He says he has not slept since.",
            "His post was the inner gate, the fenced part of the building the warehouse leases to what its paperwork calls the Contract Annex. Twice a week, he said, a refrigerated truck came at three in the morning from a carrier he did not know. The freight lift went down past the second level. The company says there is no third level.",
            "He watched the Annex camera monitor. On it, he said, was a room with an observation window, and in the room something thin and pale, bald, with big dull eyes, in a hospital band. The clipboard by the monitor logged the room as Subject 7. It was never moving on the screen. It was by the glass in one frame and in the far corner in the next, and never anywhere in between. He said the night he quit, a voice on his radio called his own check-in back to him, in his voice, a minute after he had called it.",
            "The warehouse declined to comment on leased space. A spokesman at the Federal Medical Center, asked whether any patient had been moved to a private facility in Springfield, said every patient in its custody is accounted for. Asked whether he had been asked that before, he said he could not discuss it.",
            "The guard wants nothing, he said. He wanted it written down. It has been.",
        ],
        "side": [
            ("Rail spur to Kearney^gets night traffic", [
                "SPRINGFIELD - Neighbors along the rail spur north of Kearney Street say a single refrigerated car has been moving on the line after midnight, with no engine noise they can hear until it is past.",
                "The railroad says the spur is active and the schedule is the customer's business.",
            ]),
            ("Cruise night tonight^on the Square", [
                "SPRINGFIELD - The Route 66 cruise lines up on Park Central Square at dusk. Police ask drivers to keep it to a crawl on the circle and a dull roar on St. Louis Street.",
                "Food vendors open at six. The weather says it will finally behave.",
            ]),
        ],
    },
]

FLIERS = [
    {
        "key": "Weekender", "art": "weekender", "title": "Flier: Greene County weekender",
        "plain": [
            "GREENE COUNTY WEEKENDER",
            "Where to go when the house is too hot.",
            "Park Central Square is the middle of town. The cruise still happens. The pigeons work weekends.",
            "Dickerson Park Zoo is north, by the fairgrounds. The Ozark Empire Fair runs July 30 through August 8, 1993. Theme on the book: Ham It Up at the Fair.",
            "Fantastic Caverns is the drive-through cave north of the city. Sixty degrees. Jeep. No treasure unless the gift shop counts.",
            "Sequiota Park, on South Lone Pine, has the spring and Fisher's Cave.",
            "Wilson's Creek National Battlefield is southwest. Stay on the path. The sheriff is tired of the ridge.",
            "The Square is the middle. Everything else is a decision.",
        ],
    },
    {
        "key": "Tour", "art": "tour", "title": "Flier: Fantastic Caverns tour",
        "plain": [
            "FANTASTIC CAVERNS - Ride the cave. Keep your arms in.",
            "North of Springfield. The jeep-drawn tour is the one you want. The cave stays near sixty degrees, which in July is a kind of genius.",
            "Tours run all day. The gift shop runs longer.",
            "Do not write your name on the rock. The rock is older than your name, and ruder.",
        ],
    },
    {
        "key": "Battle", "art": "battle", "title": "Flier: Wilson's Creek",
        "plain": [
            "WILSON'S CREEK NATIONAL BATTLEFIELD - August 10, 1861. The grass remembers.",
            "Southwest of Springfield, on the ground where the battle was fought. Living-history weekend leads up to the anniversary.",
            "The visitor path is the path. Dogs on leashes. Rumors on leashes too.",
            "The ridge has been loud at night. Staff calls it wildlife. Hike in daylight anyway.",
        ],
    },
    {
        "key": "Bears", "art": "bears", "title": "Flier: SMSU Bears",
        "plain": [
            "SMSU BEARS - Southwest Missouri State. Not the other name.",
            "The school on the south side is SMSU. It will keep that name for a while yet.",
            "Fall camp talk is already too loud. Wear maroon. Park where the sign says. The sign is older than the argument.",
            "Go Bears. Bring a hat. The concrete gives the sun back.",
        ],
    },
    {
        "key": "Shrine", "art": "shrine", "title": "Flier: Shrine Mosque",
        "plain": [
            "SHRINE MOSQUE - The marquee is the honest part.",
            "Abou Ben Adhem Shrine Mosque, downtown. Shows posted on the marquee are the shows.",
            "Park early or walk from the Square. Commercial Street is awake on cruise night.",
            "No refunds on weather. It is Missouri.",
        ],
    },
    {
        "key": "Swim", "art": "swim", "title": "Flier: Doling Park",
        "plain": [
            "DOLING PARK - Swim in the lake. Not in the pit.",
            "The park lake is staffed and posted. Use it.",
            "The old Garrett quarry next door is fenced. The pit is flooded. The fence is new. The sign is short because the idea is short.",
            "Ice cream is in the park. Heroics are not. Lifeguard on duty, noon to dusk.",
        ],
    },
]

# Subject 7's observation log. Must agree with the Subject story above and
# with Tooltip_SGF_LabReport (tools/make_legend_loot.py).
LAB_REPORT = {
    "title": "Lab Report Page",
    "entries": [
        "0614  S7 at rest, NE corner. Did not move in a 4 hr watch.",
        "0615  Cam 2 tape: S7 at glass 0312, NE corner 0313. Nothing between frames.",
        "0617  Tissue to north farm per Dr. V. Third requisition this month.",
        "0619  K-1 fed 300 lb shank. Chain checked. 7th link worn bright.",
        "0622  S7 repeated night gate's radio check in the guard's voice. Guard removed.",
        "0624  Graft 3 and 4 (north farm) closing wounds same day. Same as K-1 in 1990.",
        "0626  Do not speak to S7. Do not feed by hand. Do not look away at feeding.",
        "0628  ...responds only when unobserved. Movement between frames, never within one.",
    ],
    "note": "Recommend the observation window be bricked up. Recommend we stop.",
    "plain": [
        "OZARK REGIONAL COLD STORAGE - CONTRACT ANNEX. Level 3 (Sealed). Restricted distribution. Form OBS-4.",
        "Observation log, sealed wing, level 3. Subject: 7. Received: November 1989. File K-3/7. Shift 2200 to 0600, June 28, 1993.",
        "June 14. S7 at rest in the northeast corner. Did not move in a four-hour watch.",
        "June 15. Camera 2 tape: S7 at the glass at 0312, in the northeast corner at 0313. Nothing between frames.",
        "June 17. Tissue to the north farm per Dr. V. Third requisition this month.",
        "June 19. K-1 fed 300 pounds of shank. Chain checked. Seventh link worn bright.",
        "June 22. S7 repeated the night gate's radio check in the guard's voice. Guard removed.",
        "June 24. Graft 3 and 4 (north farm) closing wounds the same day. Same as K-1 in 1990.",
        "June 26. Do not speak to S7. Do not feed by hand. Do not look away at feeding.",
        "June 28. ...responds only when unobserved. Movement between frames, never within one.",
        "Handwritten at the bottom: Recommend the observation window be bricked up. Recommend we stop.",
        "Stamped: NOT FOR TRANSFER.",
    ],
}

# ---------------------------------------------------------------- layout
#
# The game can only set layout text in its own SDF fonts, and the thin Old
# Standard face at newspaper sizes came out grey and blurred. So the words of
# every News-Leader issue and the lab report are typeset here in AhmiPrint
# (assets/papers/fonts, SIL OFL 1.1) onto a transparent ink layer, shipped as
# assets/papers/ship/Ink_*.png. The paper stack, rules, photo and page shade
# stay layout elements, as in the vanilla papers. The ink layer is drawn at
# INK_K times the layout size, the same ratio as the fliers (1240 px for 800).
#
# Sizes are font sizes in layout pixels. The game shows a page at about 0.85
# of its layout size on a 1080p screen; AhmiPrint's x-height is 0.58 em, so
# body copy at 13 px has a 6.5 px x-height on screen, about a third
# taller than the old 0.4-scale Old Standard, and with much heavier strokes.

W, H = 880, 1000          # top sheet
INK_K = 1.55
INK_RGB = (22, 20, 18)
INK_A = 240
PRINT_FONTS = ROOT.parent / "assets" / "papers" / "fonts"
SHIP = ROOT.parent / "assets" / "papers" / "ship"

BODY_PX = 13.0            # story text
BODY_LEAD = 1.4         # AhmiPrint has tall caps and long descenders
DATE_PX = 11.5            # dateline under the nameplate
EAR_HEAD_PX = 12.5
EAR_PX = 11.5
HEAD_MAX_PX = 44.0        # lead headline
DECK_PX = 17.0
SIDE_HEAD_PX = 16.0
BYLINE_PX = 11.5
CAPTION_PX = 12.0
CREDIT_PX = 10.0


class Ink:
    """A transparent page the size of a layout, typeset in AhmiPrint."""

    def __init__(self, w: float, h: float, rgb=INK_RGB, alpha: int = INK_A):
        from PIL import Image, ImageDraw
        self.w, self.h = w, h
        self.im = Image.new("RGBA", (round(w * INK_K), round(h * INK_K)), rgb + (0,))
        self.draw = ImageDraw.Draw(self.im)
        self.fill = rgb + (alpha,)

    @staticmethod
    def font(px: float, bold: bool):
        return _print_font(round(px * INK_K), bold)

    def width(self, s: str, px: float, bold: bool = False) -> float:
        return self.font(px, bold).getlength(s) / INK_K

    def wrap(self, s: str, px: float, bold: bool, width: float | None) -> list[str]:
        """'^' is a line break; long lines break between words to fit width."""
        out = []
        for para in s.split("^"):
            if width is None:
                out.append(para)
                continue
            indent = len(para) - len(para.lstrip(" "))
            words = para.split()
            line = " " * indent
            for word in words:
                trial = (line + " " + word) if line.strip() else line + word
                if self.width(trial, px, bold) <= width or not line.strip():
                    line = trial
                else:
                    out.append(line)
                    line = word
            out.append(line)
        return out

    def text(self, s: str, x: float, y: float, px: float, bold: bool = False, width: float | None = None,
             pivot_x: float = 0.0, lead: float = BODY_LEAD, fill=None) -> float:
        """Set s with its first line's top at y. Returns the block height:
        every line but the last at the leading, the last at its full ink (INK_EM)."""
        f = self.font(px, bold)
        lines = self.wrap(s, px, bold, width)
        for i, line in enumerate(lines):
            lx = x - pivot_x * self.width(line, px, bold)
            self.draw.text((lx * INK_K, (y + i * px * lead) * INK_K), line, font=f,
                           fill=fill or self.fill, anchor="la")
        return block_h(len(lines), px, lead)

    def height(self, s: str, px: float, bold: bool, width: float | None, lead: float = BODY_LEAD) -> float:
        return block_h(len(self.wrap(s, px, bold, width)), px, lead)

    def save(self, name: str) -> str:
        SHIP.mkdir(parents=True, exist_ok=True)
        self.im.save(SHIP / name, optimize=True)
        return TEX + name


# AhmiPrint's ink runs from its ascender (anchor "la") to below the descender:
# about 1.3 em. A block's last line needs that much room, not just the leading.
INK_EM = 1.3


def block_h(lines: int, px: float, lead: float) -> float:
    return 0.0 if lines <= 0 else (lines - 1) * px * lead + px * INK_EM


_FONT_CACHE: dict = {}


def _print_font(size: int, bold: bool):
    from PIL import ImageFont
    key = (size, bold)
    if key not in _FONT_CACHE:
        name = "AhmiPrint-Bold.ttf" if bold else "AhmiPrint-Regular.ttf"
        _FONT_CACHE[key] = ImageFont.truetype(str(PRINT_FONTS / name), size)
    return _FONT_CACHE[key]


def n(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def tex(**kw) -> str:
    order = ["texture", "x", "y", "width", "height", "pivotX", "pivotY", "scaleX", "scaleY", "angle", "r", "g", "b", "a"]
    parts = ["type:texture"] + [f"{k}:{n(kw[k]) if isinstance(kw[k], (int, float)) else kw[k]}" for k in order if k in kw]
    return "<" + ", ".join(parts) + ">"


def sdf_text(s: str, x: float, y: float, scale: float, font: str, auto: float | None = None,
             lead: float | None = None, ink: str = "r:0, g:0, b:0, a:0.9", embolden: float = 0.0,
             outline_rgb: tuple[float, float, float] = (0, 0, 0)) -> str:
    """A text element in one of the game's SDF fonts. embolden > 0 sets
    outlineThick: the shader moves the glyph edge from 0.5 to (1 - t) / 2 and
    fills the band in outlineColor, so an outline the colour of the ink makes
    the strokes heavier."""
    parts = ["type:text", f"x:{n(x)}", f"y:{n(y)}", ink, f"scaleX:{n(scale)}", f"scaleY:{n(scale)}"]
    if auto:
        parts.append(f"autoWidth:{n(auto)}")
    if lead is not None:
        parts.append(f"textLeading:{n(lead)}")
    if embolden:
        r, g, b = outline_rgb
        parts += [f"outlineThick:{n(embolden)}", f"outlineColorR:{n(r)}", f"outlineColorG:{n(g)}",
                  f"outlineColorB:{n(b)}", "outlineColorA:1"]
    parts.append(f"font:{font}")
    return "<" + ", ".join(parts) + ">" + s


def fit_body(ink: Ink, paragraphs: list[str], width: float, height: float, more: str) -> str:
    """Body copy in vanilla style ('^' between paragraphs, indented), cut to the
    lines that fit, with a continued line when it does not all fit."""
    body = "^".join("   " + p for p in paragraphs)
    lines = ink.wrap(body, BODY_PX, False, width)
    room = int(height // (BODY_PX * BODY_LEAD))
    if len(lines) <= room:
        return body
    keep = room - 1
    out = []
    for para in paragraphs:
        trial = out + ["   " + para]
        if len(ink.wrap("^".join(trial), BODY_PX, False, width)) <= keep:
            out = trial
            continue
        ws = para.split(" ")
        lo = 0
        for cut in range(1, len(ws) + 1):
            if len(ink.wrap("^".join(out + ["   " + " ".join(ws[:cut])]), BODY_PX, False, width)) <= keep:
                lo = cut
            else:
                break
        if lo:
            out.append("   " + " ".join(ws[:lo]))
        break
    return "^".join(out) + "^" + more


def fit_headline(ink: Ink, s: str, width: float, max_px: float) -> tuple[str, float, int]:
    one = ink.width(s, 1.0, True)
    if one * max_px <= width:
        return s, max_px, 1
    if one * max_px * 0.68 <= width:
        return s, width / one, 1
    words = s.split(" ")
    best = None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        w = max(ink.width(a, 1.0, True), ink.width(b, 1.0, True))
        if best is None or w < best[0]:
            best = (w, a + "^" + b)
    return best[1], min(max_px, width / best[0]), 2


def front_page(p: dict) -> str:
    date = datetime.date(1993, 7, p["day"])
    weekday = date.strftime("%A").upper()
    price = "$1.25" if p.get("sunday") else "35c"
    pages = "148 PAGES" if p.get("sunday") else "40 PAGES"
    ink = Ink(W, H)
    els = [f"<type:parent, width:{W + 15}, height:{H + 10}>"]
    # the stack, as the vanilla papers draw it
    for (px, ang, grey) in ((-0.012, 0.1, 0.5686), (-0.009, -0.4, 0.6470), (-0.006, -0.25, 0.7254), (-0.003, 0.2, 0.8039)):
        els.append(tex(width=W, height=H, pivotX=px, pivotY=0, angle=ang if p["day"] % 2 else -ang, r=grey, g=grey, b=grey))
    els.append(tex(width=W, height=H, r=0.8823, g=0.8705, b=0.8431))
    # a lighter wrinkle or stain than before, so it never sits on the words
    if p["day"] % 2:
        els.append(tex(texture=VAN + "paper_wrinkles_1.png", width=W, height=H, a=0.3))
    else:
        els.append(tex(texture=VAN + "paper_stains_1.png", width=W, height=H, a=0.25))
    # nameplate and date line
    els.append(tex(x=W / 2, y=18, width=W - 30, height=7, pivotX=0.5, pivotY=0.5, r=0, g=0, b=0, a=0.9))
    els.append(tex(texture=TEX + "Masthead_NewsLeader.png", x=W / 2, y=26, width=760, height=114, pivotX=0.5, a=0.92))
    els.append(tex(x=W / 2, y=146, width=W - 30, height=3, pivotX=0.5, pivotY=0.5, r=0, g=0, b=0, a=0.9))
    ink.text(f"Vol. 101, No. {p['no']}", 18, 153, DATE_PX, True)
    ink.text(f"SPRINGFIELD, MISSOURI, {weekday}, JULY {p['day']}, 1993", W / 2, 153, DATE_PX, True, pivot_x=0.5)
    ink.text(f"{pages} - {price}", W - 18, 153, DATE_PX, True, pivot_x=1)
    els.append(tex(x=W / 2, y=174, width=W - 30, height=7, pivotX=0.5, pivotY=0.5, r=0, g=0, b=0, a=0.9))
    # two ears: weather and the index
    ear_y, ear_h = 184, 62
    for i, (head, body) in enumerate((("WEATHER", p["weather"]),
                                      ("INSIDE", "Ozarks Living B1 - Sports C1 - Comics D6 - Classified D8"))):
        bx = 18 + i * (W - 36) / 2 + (6 if i else 0)
        bw = (W - 36) / 2 - 6
        els.append(tex(x=bx, y=ear_y, width=bw, height=ear_h, r=0, g=0, b=0, a=0.85))
        els.append(tex(x=bx + 3, y=ear_y + 3, width=bw - 6, height=ear_h - 6, r=0.86, g=0.85, b=0.83))
        ink.text(head, bx + 10, ear_y + 7, EAR_HEAD_PX, True)
        ink.text(body, bx + 10, ear_y + 23, EAR_PX, width=bw - 20, lead=1.3)
    # lead headline across the page
    top = ear_y + ear_h + 10
    head, hs, hl = fit_headline(ink, p["headline"], W - 40, HEAD_MAX_PX)
    ink.text(head, W / 2, top, hs, True, pivot_x=0.5, lead=1.15)
    y0 = top + block_h(hl, hs, 1.15) + 9
    els.append(tex(x=W / 2, y=y0 - 7, width=W - 30, height=2, pivotX=0.5, r=0, g=0, b=0, a=0.9))
    # left column: deck, byline, body
    lx, lw = 20, 272
    yb = y0 + ink.text(p["deck"], lx, y0, DECK_PX, True, width=lw, lead=1.25) + 6
    els.append(tex(x=lx + lw / 2, y=yb, width=80, height=2, pivotX=0.5, r=0, g=0, b=0, a=0.9))
    ink.text("By the News-Leader staff", lx, yb + 8, BYLINE_PX, True)
    yt = yb + 30
    body = fit_body(ink, p["lead"], lw, H - 18 - yt, "(See " + p["key"].upper() + ", Page 6A)")
    ink.text(body, lx, yt, BODY_PX, width=lw)
    els.append(tex(x=lx + lw + 11, y=y0, width=2, height=H - 16 - y0, r=0, g=0, b=0, a=0.85))
    # photo, credit, caption
    fx, fw = lx + lw + 24, W - (lx + lw + 24) - 18
    fh = fw * 2 / 3
    els.append(tex(x=fx - 2, y=y0 - 2, width=fw + 4, height=fh + 4, r=0, g=0, b=0, a=0.9))
    els.append(tex(texture=TEX + f"Photo_{p['photo']}.png", x=fx, y=y0, width=fw, height=fh, r=0.88, g=0.875, b=0.86))
    ink.text("NEWS-LEADER PHOTO", fx + fw, y0 + fh + 4, CREDIT_PX, pivot_x=1)
    ys = y0 + fh + 17 + ink.text(p["caption"], fx, y0 + fh + 17, CAPTION_PX, True, width=fw, lead=1.3) + 8
    # two secondary stories in ruled columns
    els.append(tex(x=fx, y=ys, width=fw, height=3, r=0, g=0, b=0, a=0.9))
    cw = (fw - 24) / 2
    for i, (shead, paras) in enumerate(p["side"]):
        cx = fx + i * (cw + 24)
        yy = ys + 11 + ink.text(shead, cx, ys + 11, SIDE_HEAD_PX, True, width=cw, lead=1.22) + 6
        sb = fit_body(ink, paras, cw, H - 18 - yy, "(Page " + str(2 + i) + "A)")
        ink.text(sb, cx, yy, BODY_PX, width=cw)
    els.append(tex(x=fx + cw + 11, y=ys + 12, width=2, height=H - 28 - ys, r=0.3, g=0.3, b=0.3, a=0.8))
    # the words, then the page shade, as vanilla
    els.append(tex(texture=ink.save(f"Ink_News_{p['key']}.png"), width=W, height=H))
    els.append(tex(texture=VAN + "KK_Gradient_1.png", width=W, height=H + 1, pivotX=0.0004, pivotY=0.0004, a=1))
    return "".join(els)


def flier_page(art: str) -> str:
    return ("<type:parent, width:800, height:1131>"
            + tex(texture=TEX + f"Flier_{art}.png", x=0, y=0, width=800, height=1131))


def lab_page() -> str:
    """Typed entries on the ruled lines of LabReport_Form.png (1240x1754 shown at 800x1131)."""
    k = 800 / 1240
    LW, LH = 800, 1131
    els = [f"<type:parent, width:{LW}, height:{LH}>",
           tex(width=LW, height=LH, pivotX=-0.006, pivotY=0, angle=0.6, r=0.55, g=0.55, b=0.55),
           tex(texture=TEX + "LabReport_Form.png", x=0, y=0, width=LW, height=LH)]
    # first ruled line in the form: header block ends at y=468, rules from 532 every
    # LAB_RULE_PITCH (46) px, as tools/make_paper_art.py build_lab_form() draws them
    first, pitch = 532 * k, 46 * k
    ink = Ink(LW, LH, rgb=(30, 30, 52), alpha=245)
    px = 16.0
    left, width = 180 * k, (1140 - 180) * k
    rows = []
    for entry in LAB_REPORT["entries"]:
        rows += ink.wrap(entry, px, False, width)
    # each row sits on its rule: the baseline is a little above the line
    f = ink.font(px, False)
    asc = -f.getbbox("H", anchor="ls")[1] / INK_K
    for i, row in enumerate(rows):
        ink.text(row, left, first + i * pitch - asc - 3, px)
    els.append(tex(texture=ink.save("Ink_LabReport.png"), width=LW, height=LH))
    # the handwritten note stays in the game's Caveat hand, larger and heavier
    note_y = first + pitch * len(rows) + 4
    els.append(sdf_text(LAB_REPORT["note"], left, note_y, 0.95, "SdfCaveat",
                        auto=width / 0.95 * 0.95, ink="r:0.55, g:0.08, b:0.06, a:0.95",
                        embolden=0.24, outline_rgb=(0.55, 0.08, 0.06)))
    return "".join(els)


def plain(paragraphs: list[str]) -> str:
    return "\\n\\n".join(paragraphs)


def paper_plain(p: dict) -> list[str]:
    out = [p["headline"].upper(), p["deck"] + "."] + p["lead"] + ["Photo: " + p["caption"]]
    for shead, paras in p["side"]:
        out.append(shead.replace("-^", "").replace("^", " ").upper())
        out += paras
    return out


def title_of(p: dict) -> str:
    return f"Springfield News-Leader - July {p['day']}, 1993"


def build() -> tuple[dict, dict]:
    media: dict[str, str] = {}
    words: dict[str, str] = {}

    def add(prefix: str, title: str, rich: str, article: list[str]) -> None:
        media[f"Print_Media_Sgf{prefix}_title"] = title
        media[f"Print_Media_Sgf{prefix}_info"] = rich
        words[f"Print_Text_Sgf{prefix}_title"] = title
        words[f"Print_Text_Sgf{prefix}_info"] = plain(article)

    for p in ISSUES:
        add("News_" + p["key"], title_of(p), front_page(p), paper_plain(p))
    for fl in FLIERS:
        add("Flier_" + fl["key"], fl["title"], flier_page(fl["art"]), fl["plain"])
    add("LabReport", LAB_REPORT["title"], lab_page(), LAB_REPORT["plain"])
    return media, words


def check(media: dict, words: dict) -> None:
    fonts = {name: pm.font(name) for name in pm.FONT_FILES}
    for key, blob in list(media.items()) + list(words.items()):
        assert "%" not in blob, f"{key}: '%' must not appear"
        assert blob.isascii(), f"{key}: non-ASCII text"
        if key.endswith("_info") and key.startswith("Print_Media"):
            assert blob.count("<") == blob.count("<type:"), f"{key}: '<' in readable text"
            for el in pm.parse(blob):
                if el.get("type") == "text":
                    f = fonts[el["font"]]
                    missing = {c for c in el["_text"] if c != "^" and not f.has(c)}
                    assert not missing, f"{key}: glyphs {missing} not in {el['font']}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--preview", action="store_true")
    args = ap.parse_args(argv)
    media, words = build()
    check(media, words)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "Print_Media.json").write_text(json.dumps(media, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    (OUT / "Print_Text.json").write_text(json.dumps(words, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    print(f"wrote {OUT} media={len(media)} text={len(words)}")
    if args.preview:
        out = ROOT.parent / "output" / "papers" / "preview"
        out.mkdir(parents=True, exist_ok=True)
        roots = [out.parent / "previewroot", pm.GAME]
        stage = roots[0] / "media" / "textures" / "printMedia" / "Springfield"
        stage.mkdir(parents=True, exist_ok=True)
        for png in (ROOT.parent / "assets" / "papers" / "ship").glob("*.png"):
            (stage / png.name).write_bytes(png.read_bytes())
        for key, blob in media.items():
            if key.endswith("_info"):
                pm.render(blob, roots).convert("RGB").save(out / (key[len("Print_Media_Sgf"):-5] + ".png"))
        print(f"previews in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
