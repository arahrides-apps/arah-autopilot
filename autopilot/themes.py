"""What to search for, and what a photo must show, so every picture is from Jamaica and fits the words next to it.
THEMES: a topic (road trip, food, couples...) -> search queries + words the photo description must contain.
ATTRACTIONS: a town/city -> its real attractions, so a Kingston post gets Devon House or the Art Walk, not a random beach."""
import re

# A photo's description must say it is Jamaica (a place name, an attraction, or the word itself).
JA = re.compile(r"jamaica|jamaican|kingston|montego|negril|ocho rios|port antonio|portland|blue mountain|treasure beach|dunn|reggae|rasta|marley|ackee|jerk|blue hole|"
                r"st\.? ann|mandeville|black river|ys falls|y\.s\.|bamboo avenue|holland bamboo|reach falls|mayfield|martha brae|rick'?s|seven mile|doctor'?s cave|"
                r"devon house|emancipation|port royal|hellshire|lime cay|boston bay|frenchman|fern gully|konoko|mystic mountain|appleton|bob marley|trench town|"
                r"falmouth|runaway bay|discovery bay|bluefields|whitehouse|hope gardens|nine mile|rio grande|somerset falls|winnifred|pelican bar|lovers leap|cockpit|accompong|"
                r"sangster|norman manley|ian fleming|rose hall|hip strip|devon|jah|dancehall|ska\b", re.I)

# Places only (no culture words like reggae, rasta or jerk, which also describe photos taken far from Jamaica).
# Without the AI, a web photo's own title or description must name one of these.
JA_PLACE = re.compile(r"jamaica|kingston|montego|negril|ocho rios|port antonio|portland parish|blue mountains? (?:jamaica|peak)|treasure beach|dunn'?s river|"
                      r"blue hole|st\.? ann|mandeville|black river|ys falls|bamboo avenue|holland bamboo|reach falls|mayfield falls|martha brae|"
                      r"rick'?s caf[eé] negril|doctor'?s cave|devon house|emancipation park|port royal|hellshire|lime cay|boston bay|frenchman'?s cove|fern gully|"
                      r"konoko|mystic mountain|appleton|trench town|falmouth|runaway bay|discovery bay|bluefields|hope gardens|nine mile|rio grande|"
                      r"somerset falls|winnifred|pelican bar|lovers'? leap|cockpit country|accompong|sangster|norman manley|ian fleming|rose hall|hip strip|"
                      r"st\.? (?:elizabeth|james|mary|thomas|catherine|andrew|ann)|westmoreland|trelawny|clarendon|manchester parish|hanover", re.I)

ATTRACTIONS = {
    "kingston": ["Kingston Art Walk", "downtown Kingston skyline", "Emancipation Park Kingston", "Devon House Kingston", "Bob Marley Museum Kingston", "Trench Town Kingston",
                 "Hope Gardens Kingston", "Port Royal Jamaica", "Lime Cay Kingston", "National Gallery Jamaica", "Blue Mountains Kingston view"],
    "ocho rios": ["Ocho Rios town", "Dunn's River Falls", "Fern Gully Ocho Rios", "Blue Hole Ocho Rios", "Mystic Mountain Ocho Rios", "Konoko Falls", "Ocho Rios Jamaica beach", "Green Grotto Caves"],
    "montego bay": ["Montego Bay Hip Strip", "Doctor's Cave Beach Montego Bay", "Rose Hall Great House", "Montego Bay Jamaica", "Martha Brae river rafting", "Montego Bay waterfront"],
    "negril": ["Negril Seven Mile Beach", "Rick's Cafe Negril", "Negril lighthouse", "Negril sunset", "Negril cliffs", "Mayfield Falls"],
    "port antonio": ["Blue Lagoon Port Antonio", "Reach Falls Portland", "Frenchman's Cove Portland", "Boston Bay Jamaica", "Rio Grande rafting Port Antonio", "Port Antonio Jamaica", "Winnifred Beach"],
    "treasure beach": ["Treasure Beach Jamaica", "Pelican Bar Jamaica", "YS Falls Jamaica", "Black River safari Jamaica", "Lovers Leap Jamaica", "Bamboo Avenue Jamaica"],
    "mandeville": ["Mandeville Jamaica town", "Mandeville Manchester Jamaica hills", "Bamboo Avenue Jamaica", "Holland Bamboo Jamaica", "Jamaica countryside hills", "Black River Jamaica"],
    "blue mountains": ["Blue Mountains Jamaica coffee", "Blue Mountain Jamaica view", "Blue Mountain coffee farm Jamaica", "Holywell Blue Mountains"],
    "st ann": ["Discovery Bay Jamaica", "Runaway Bay Jamaica", "St Ann Jamaica", "Nine Mile Bob Marley"],
}

# theme -> (queries, regex the photo description must match, people allowed)
THEMES = {
    "xmas": (["Jamaica Christmas", "Jamaica Christmas Grand Market", "Jamaica Christmas family beach", "Jamaica sorrel Christmas drink", "Jamaica Christmas lights Kingston",
              "Jamaica Jonkanoo", "Jamaica family reunion holiday", "Jamaica Christmas dinner"],
             r"christmas|xmas|santa|grand market|sorrel|jonkanoo|holiday|lights|family|reunion|gift|festive", True),
    "fashion": (["Jamaica fashion week runway", "Jamaica fashion show models", "Ocho Rios fashion", "Jamaican designer runway"],
                r"fashion|runway|model|designer|style", True),
    "road": (["Holland Bamboo Jamaica", "Reach Falls Jamaica", "Jamaica highway road", "Jamaica road trip", "Jamaica roadside fruit stand", "Jamaica coconut water vendor",
              "Bamboo Avenue Jamaica", "Jamaica countryside road", "Jamaica mountain road", "Jamaica roadside jerk stand"],
             r"road|highway|bamboo|route|drive|fruit|coconut|vendor|stand|roadside|falls|countryside|mountain|hill|village|market", True),
    "food": (["bun and cheese Jamaica", "Jamaica jerk chicken", "Jamaican patty", "ackee and saltfish", "Jamaica fruit vendor", "Jamaica coconut water", "Jamaica river cooking food",
              "Jamaica street food", "Jamaican breakfast", "Jamaica roadside jerk", "juicy beef patty close up", "Jamaican beef patty cheese coco bread", "jerk pit smoke Jamaica", "jerk shack Boston Bay"],
             r"bun|cheese|jerk|patty|ackee|saltfish|fruit|coconut|food|cook|market|vendor|stand|breakfast|dish|fish|festival|rice", True),
    "river": (["Jamaica river people swimming", "Jamaica river cooking friends", "Jamaica waterfall swimming people", "Jamaica river rafting", "Jamaica riverside picnic"],
              r"river|falls|waterfall|swim|raft|cook|picnic|pool|creek", True),
    "culture": (["Jamaica reggae music", "Jamaica Rastafari culture", "Jamaica street art", "Jamaica dancehall", "Jamaica carnival", "Jamaica drummers", "Jamaican culture festival",
                 "Bob Marley Museum", "Jamaica Art Walk Kingston"],
                r"reggae|music|rasta|culture|art|mural|dance|carnival|drum|festival|marley|band|street|craft", True),
    "couple": (["Black couple Jamaica beach", "couple Jamaica vacation", "mixed couple Jamaica beach", "couple Jamaica waterfall", "romantic Jamaica sunset couple", "couple Jamaica Negril"],
               r"couple|romantic|honeymoon|two|together|love", True),
    "family": (["Black family Jamaica beach", "Jamaican family vacation", "Jamaican mother and child", "Jamaican father and daughter", "mixed family Jamaica beach", "Jamaican grandmother with grandchildren", "Jamaican mother and son", "Black family river Jamaica"],
               r"family|kids|children|child|parents|together|group", True),
    "group": (["friends Jamaica beach", "group of friends Jamaica", "friends Jamaica waterfall", "Jamaica friends road trip", "Jamaica group vacation party"],
              r"friends|group|together|party|people|crowd|team", True),
    "solo": (["solo traveler Jamaica", "woman traveler Jamaica", "man Jamaica beach", "Jamaica traveler hiking", "Jamaica beach walk"],
             r"solo|traveler|traveller|alone|hiker|woman|man|walk|tourist|person", True),
}
PEOPLE = ["couple", "family", "group", "solo"]
GENERIC_BOOKING = ["road", "couple", "group", "family", "river", "culture", "food"]

def attractions_for(place):
    p = (place or "").lower()
    for k, v in ATTRACTIONS.items():
        if k in p or p in k:
            return k, v
    return None, []

def attraction_words(city):
    """Words that count as 'this place' in a photo description: the city and each attraction's own name."""
    out = {city}
    for q in ATTRACTIONS.get(city, []):
        w = re.sub(r"\b(jamaica|kingston|town|view|beach|coffee|farm|hills|rafting|safari|river|sunset|cliffs|waterfront)\b", "", q.lower()).strip()
        if len(w) > 3:
            out.add(w)
    return sorted(out)


# ---- time of year: a photo of an event is only used when that event is near (Carnival is in April, so no Carnival photos in November)
SEASONAL = [   # (words in the photo's name/description, months it may be used)
    (re.compile(r"carnival|j'?ouvert|bacchanal|\bmas\b|masquerade|soca", re.I), {3, 4}),
    (re.compile(r"christmas|santa|xmas|grand market|jonkanoo|john canoe", re.I), {11, 12}),
    (re.compile(r"easter|bun and cheese festival", re.I), {3, 4}),
    (re.compile(r"independence|emancipation day|heroes day", re.I), {7, 8, 10}),
    (re.compile(r"reggae sumfest|sumfest", re.I), {7, 8}),
    (re.compile(r"reggae marathon", re.I), {11, 12}),
    (re.compile(r"jamaica cup", re.I), {11}), (re.compile(r"fashion week", re.I), {11}),
    (re.compile(r"spring break|summer", re.I), {3, 4, 5, 6, 7, 8}),
]
def out_of_season(text, month):
    t = text or ""
    return any(rx.search(t) and month not in months for rx, months in SEASONAL)

# ---- things that make a photo wrong for a car-rental brand even when the place matches
JUNK = re.compile(r"cannabis|marijuana|\bweed\b|ganja|hemp|\bdrugs?\b|smoking|cigar|joint\b|bong|vape|"
                  r"cartoon|animation|animated|\b3d\b|render|vector|motion graphic|abstract|particles|\bloop\b|green screen|chroma|"
                  r"tennis|pickleball|racket|racquet|jamaica cup|"
                  r"bikini|lingerie|\bsexy\b|\bfeet\b|\bfoot\b|toes|"
                  r"\bsnow|snowy|\bski(ing|er|ers|s)?\b|glacier|alps|alpine|autumn|\bfall foliage|fall colou?rs|pine forest|\bdesert|dune|iceland|norway|switzerland|"
                  r"burger|hamburger|pizza|sushi|hot ?dog|fries|kebab|taco|noodle|"
                  r"polic|\bmask|covid|protest|riot|soldier|military|army|\bgun|weapon|funeral|coffin|hospital|accident|crash|arrest|prison|"
                  r"illustrat|drawing|painting|painted|engraving|lithograph|oil on|watercolo|sketch|poster|postcard|stamp|coin|banknote|"
                  r"portrait of|\bbust\b|\bmap\b|diagram|chart|flag of|coat of arms|logo|screenshot|\bmeme\b|"
                  r"railroad|railway|rail yard|rail tracks|train station|subway|\bmetro\b|locomotive|jamaica station|jamaica avenue|jamaica plain|queens|new york|\bnyc\b|long island|lirr|brooklyn|manhattan|boston(?! bay| beach)|"
                  r"\brac(e|es|ing)\b|race ?car|rally|motorsport|formula|nascar|\bdrift(ing)?\b|drag race|go-?kart|karting|speedway|circuit|grand prix|hot ?rod|muscle car|classic car|old car|oldtimer|car show|rusty|rust\b|wreck|junkyard|abandoned car|"
                  r"history photo|historical photo|vintage|archiv|antique|sepia|black and white|black & white|monochrome|b&w|plantation ruins|\b(?:18|19)\d\d\b|\b200[0-7]\b", re.I)

EVENT_THEMES = [(re.compile(r"fashion", re.I), "fashion")]
def event_theme(*texts):
    t = " ".join(texts)
    for rx, th in EVENT_THEMES:
        if rx.search(t):
            return th


# What a slide talks about -> the photo to search for, so the picture matches the words (coconut water -> coconut vendor, grandma -> grandmother with grandkids).
FOOD = re.compile(r"\b(jerk|pimento|patt(y|ies)|coco bread|fish|seafood|lobster|escovitch|snapper|bammy|festival|shrimps?|ackee|saltfish|oxtail|curry goat|brown stew|"
                  r"ice cream|soursop|breadfruit|crayfish|fish tea|soup|coconut water|coffee|rice and peas|sorrel|food|eat|eats|eating|dinner|lunch|cook|cooking|dish|plate)\b", re.I)

SLIDE_TOPICS = [
    (r"coconut", ["coconut water vendor Jamaica", "coconut tree Jamaica beach"]),
    (r"\bjerk\b|pimento", ["jerk chicken pit Jamaica", "jerk pork Boston Bay"]),
    (r"patt(y|ies)|coco bread", ["Jamaican beef patty", "Jamaican patty coco bread"]),
    (r"\bfish\b|seafood|lobster", ["fried fish Jamaica beach", "Jamaica seafood plate"]),
    (r"escovitch|snapper|parrotfish", ["escovitch fish Jamaica", "fried snapper Jamaica"]),
    (r"bammy|festival", ["bammy fried fish Jamaica", "festival dumpling Jamaica"]),
    (r"pepper(ed)? shrimp|\bshrimps?\b|middle quarters", ["Jamaican pepper shrimp", "spicy red shrimp", "pepper shrimp bag Jamaica"]),
    (r"ackee|saltfish", ["ackee and saltfish", "Jamaican breakfast ackee"]),
    (r"oxtail|curry goat|brown stew", ["Jamaican oxtail", "curry goat Jamaica"]),
    (r"ice cream|soursop", ["Devon House ice cream Kingston", "tropical ice cream cone"]),
    (r"breadfruit|crayfish", ["roasted breadfruit Jamaica", "river crayfish Jamaica"]),
    (r"fish tea|soup|steamed fish", ["Jamaican steamed fish okra", "Jamaican soup pot"]),
    (r"coffee", ["Blue Mountain coffee Jamaica", "coffee farm Jamaica"]),
    (r"\b(rice and peas|sorrel|food|foodie|eat|eats|eating|dinner|lunch|cook|cooking)\b", ["Jamaican food plate", "Jamaican family dinner"]),
    (r"grandma|grandmother|granny", ["Jamaican grandmother with grandchildren", "grandmother hugging grandchild"]),
    (r"single (mom|mum|mother)|mom and (son|daughter)|mother and (son|daughter)", ["Jamaican mother and son", "Jamaican mother and child"]),
    (r"single (dad|father)|dad and (son|daughter)|my daughter|father and (son|daughter)", ["Jamaican father and daughter", "father and daughter Jamaica beach"]),
    (r"famil|kids|children|grandkids|cousins|reunion|pickney|graduat", ["Black family Jamaica beach", "Jamaican mother and child", "Jamaican father and daughter", "mixed family Jamaica beach"]),
    (r"honeymoon|couple|wedding|romantic|two of you|anniversary", ["Black couple Jamaica beach", "couple Jamaica sunset", "mixed couple Jamaica beach"]),
    (r"friends|girls|crew|birthday|party", ["friends Jamaica beach", "group of friends Jamaica"]),
    (r"waterfall|\bfalls\b|blue hole|swim", ["waterfall Jamaica swimming", "Dunn's River Falls climbing"]),
    (r"river|raft|safari|mangrove|crocodile", ["river rafting Jamaica", "Black River Jamaica boat"]),
    (r"sunset|cliff", ["Negril cliffs sunset", "Jamaica sunset beach"]),
    (r"beach|sand|\bsea\b|ocean|seven mile", ["Jamaica beach people", "Seven Mile Beach Negril"]),
    (r"mountain|hike|holywell|peak|sunrise|mist", ["Blue Mountains Jamaica", "Blue Mountains sunrise"]),
    (r"reggae|music|fete|dancehall|boxing day", ["reggae music Jamaica", "Jamaica street party"]),
    (r"market|vendor|shop|gift|christmas", ["Jamaica market fruit vendor", "Jamaica Christmas market"]),
    (r"airport|\blanded\b|\blanding\b|flight|\bmbj\b|sangster|norman manley", ["Montego Bay Jamaica airport arrival", "Sangster airport Montego Bay"]),
    (r"cruise|ship|port", ["cruise ship Ocho Rios Jamaica", "Ocho Rios Jamaica bay"]),
    (r"road trip|windows down|bamboo|coastal road|scenic", ["Jamaica coastal road drive", "Bamboo Avenue Jamaica"]),
]

def slide_queries(text):
    """Photo searches that match what a slide says, best match first. Empty when nothing specific is mentioned."""
    t = (text or "").lower()
    return [q for rx, qs in SLIDE_TOPICS if re.search(rx, t) for q in qs]


# A photo from the web whose own title or credit names somewhere else is never used, whatever Claude says.
NOT_JAMAICA = re.compile(r"\b(usa|u\.s\.a|united states|america|california|fresno|florida|miami|new york|texas|hawaii|mexico|cancun|bahamas|cuba|dominican|punta cana|barbados|trinidad|aruba|puerto rico|haiti|st\.? lucia|antigua|grenada|cayman|costa rica|belize|brazil|colombia|canada|toronto|england|london|uk|africa|nigeria|ghana|kenya|india|thailand|bali|indonesia|philippines|vietnam|australia|spain|italy|france|greece|maldives|fiji|morocco|casablanca|marrakesh|ukraine|kyiv|kiev|russia|moscow|petersburg|china|beijing|shanghai|guangzhou|shenzhen|hong kong|taiwan|japan|tokyo|osaka|korea|seoul|germany|berlin|munich|netherlands|amsterdam|belgium|switzerland|austria|poland|czech|hungary|romania|portugal|lisbon|ireland|scotland|wales|sweden|norway|denmark|finland|turkey|istanbul|egypt|israel|dubai|emirates|saudi|qatar|pakistan|malaysia|singapore|new zealand|argentina|chile|peru|venezuela|panama|guatemala|honduras|nicaragua|el salvador|ecuador|bolivia|uruguay|curacao|bonaire|martinique|guadeloupe|st\.? martin|sint maarten|virgin islands|bermuda|turks|caicos|guyana|suriname|zanzibar|tanzania|south africa|senegal|ethiopia|las vegas|los angeles|chicago|boston, ma|atlanta|orlando|key west)\b", re.I)
