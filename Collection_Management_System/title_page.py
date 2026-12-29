"""Who wrote it, who published it, when? – reads the lines of a title page.

Title pages have followed the same pattern for centuries: the title in the
largest letters, "von" and the author, the edition, and at the foot place,
publisher and year. :func:`analyse` applies these rules to the lines the
browser recognised on a photo. No external service is involved.

``analyse(lines)`` takes ``[{'text', 'height', 'confidence'}]`` from top to
bottom and returns ``{attribute: {'value': str, 'lines': [indexes]}}`` with
attributes of :data:`lookup_providers.ATTRIBUTES`. The recognition misreads
letters, so every pattern works on a simplified spelling (see ``_plain``).

The words of title pages are listed for German, English, French, Latin,
Russian, Greek and Hebrew side by side: a page often mixes them.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from difflib import SequenceMatcher, get_close_matches

from .text_match import clean_text, fold, name_forms, similarity, telling_words

MAX_LINES = 80
MAX_LINE_LENGTH = 300


# Russian letters abolished in 1918, and the Greek final sigma
_SAME_LETTER = str.maketrans('ѣіѳѵς', 'еифиσ')


def _plain(text: str) -> str:
    """Lower case without accents: 'Göttingen,' -> 'gottingen,'."""
    text = unicodedata.normalize('NFD', text.lower().replace('ß', 'ss').translate(_SAME_LETTER))
    return ''.join(c for c in text if not unicodedata.combining(c))


# --- Vocabulary ----------------------------------------------------------------

_CITIES = '''Aachen Aarau Altenburg Altona Amsterdam Ansbach Antwerpen Arnstadt Augsburg Aurich
Baden-Baden Bamberg Barmen Basel Bautzen Bayreuth Berlin Bern Bielefeld Bonn Boston Brandenburg
Braunschweig Bremen Breslau Brünn Brüssel Budapest Budissin Chemnitz Chicago Chur Cincinnati Coburg
Colmar Cöln Cöthen Danzig Darmstadt Dessau Detmold Dorpat Dortmund Dresden Duisburg Düsseldorf
Edinburgh Eisenach Elberfeld Emden Erfurt Erlangen Essen Flensburg Florenz Frankfurt Frauenfeld Freiberg
Freiburg Freyburg Fürth Genf Gera Gießen Glogau Görlitz Gotha Göttingen Graz Greifswald Grimma
Gütersloh Halberstadt Halle Hamburg Hamm Hannover Heidelberg Heilbronn Helmstedt Helmstädt Hildburghausen
Hildesheim Hof Innsbruck Jena Karlsruhe Carlsruhe Kassel Cassel Kempten Kiel Klagenfurt Koblenz Coblenz
Köln Königsberg Konstanz Constanz Kopenhagen Köthen Krakau Kreuznach Kronstadt Lancaster Landshut Langensalza
Lausanne Leiden Leipzig Lemberg Lemgo Lindau Linz London Lübeck Ludwigsburg Lüneburg Luzern Magdeburg
Mailand Mainz Mannheim Marburg Meiningen Meissen Memmingen Merseburg Metz Milwaukee Minden Mitau Moskau
Mühlhausen München Münster Naumburg Neubrandenburg Neuwied Nordhausen Nördlingen Nürnberg Offenbach
Oldenburg Olmütz Osnabrück Oxford Paderborn Paris Passau Pesth Pest Petersburg Philadelphia Pirna Plauen
Posen Potsdam Prag Preßburg Quedlinburg Ravensburg Regensburg Reutlingen Reval Riga Rom Rostock Rotterdam
Rudolstadt Saarbrücken Salzburg Schaffhausen Schleswig Schwerin Solothurn Sondershausen Speyer Stade
Stettin Stralsund Straßburg Stuttgart Sulzbach Tübingen Trier Triest Ulm Utrecht Venedig Warschau
Weimar Wesel Wien Wiesbaden Wismar Wittenberg Wolfenbüttel Worms Würzburg Zeitz Zittau Zürich Zwickau
Cambridge Dublin Glasgow Philadelphia Baltimore Toronto Washington'''.split()
_CITY = {_plain(name): name for name in _CITIES} | {
    'wienn': 'Wien', 'zurch': 'Zürich', 'munster': 'Münster', 'new york': 'New York',
    'st. gallen': 'St. Gallen', 'st. petersburg': 'St. Petersburg', 'st. louis': 'St. Louis',
    'den haag': 'Den Haag', 'vienna': 'Wien'}
# The same places as pages in other languages name them, in simplified spelling
_CITY |= {name.strip(): line.split(':')[0].strip() for line in '''
Amsterdam: amstelodami, amstelaedami, amstelredami
Antwerpen: antverpiae, anvers, antwerp
Athen: αθηναισ, αθηναι, αθηνησι, athens
Augsburg: augustae vindelicorum
Basel: basileae, basle, bale
Bath: bath
Berlin: berolini
Birmingham: birmingham
Bologna: bononiae, bologna
Bonn: bonnae
Bordeaux: bordeaux
Braunschweig: brunsvigae
Breslau: vratislaviae
Bristol: bristol
Brüssel: bruxelles, brussels, bruxellis
Budapest: budapestini
Cambridge: cantabrigiae
Den Haag: la haye, hagae comitum, hagae-comitum, the hague
Dresden: dresdae
Edinburgh: edinburgi, edimbourg
Florenz: florentiae, firenze, florence
Frankfurt: francofurti, francofvrti, francfort
Freiburg: friburgi
Genf: genevae, geneve, geneva
Göttingen: gottingae
Haarlem: haarlem, harlem
Halle: halae
Hamburg: hamburgi
Hannover: hannoverae
Heidelberg: heidelbergae
Jena: jenae, ienae
Jerusalem: ירושלים, ירושלם
Kasan: казань, казани
Kiew: киевъ, киев, киеве
Köln: coloniae, coloniae agrippinae, cologne
Königsberg: regiomonti
Konstantinopel: κωνσταντινουπολει
Kopenhagen: hauniae, havniae, copenhagen, copenhague
Leiden: lugduni batavorum, lugduni batavor, lugduni batav, lugd. batav, leyden, leyde
Leipzig: lipsiae, leipsic, λειψια, λειψιαι
Leningrad: ленинград
Liverpool: liverpool
London: londini, londinii, londres, לונדון, лондонъ, λονδινω
Löwen: lovanii, louvain
Lüttich: leodii, liege
Lyon: lyon, lyons, lugduni
Madrid: madrid, matriti
Mailand: mediolani, milano, milan
Mainz: moguntiae
Manchester: manchester
Marburg: marburgi
Marseille: marseille
Moskau: москва, москве, moscow, moscou
München: monachii, munich
Neapel: neapoli, napoli, naples
New York: new-york, n.y
Nürnberg: norimbergae, nuremberg
Odessa: одесса, одессе
Oxford: oxonii, oxoniae
Padua: patavii, padova
Paris: parisiis, lutetiae parisiorum, lutetiae, παρισιοισ
Petrograd: петроград, петроградъ
Prag: pragae, prague, פראג
Preßburg: posonii
Riga: рига
Rom: romae, roma, rome, ρωμη
Rotterdam: roterodami
Rouen: rouen
St. Petersburg: петербургъ, петербург, петербурге, санктпетербургъ, санктпетербург, санктпетербурге, спб, petropoli, saint-petersbourg
Straßburg: argentorati, strasbourg
Stuttgart: stuttgartiae
Toulouse: toulouse
Tübingen: tubingae
Turin: taurini, torino, turin
Uppsala: upsaliae, upsala
Utrecht: trajecti ad rhenum, traiecti ad rhenum
Venedig: venetiis, venezia, venise, venice, βενετια, ενετιησι, ונציה
Warschau: варшава, varsaviae, ווארשא, ורשה, ווארשע
Wien: vindobonae, vienne, βιεννη, ווין
Wilna: вильна, ווילנא, וילנא, ווילנע
York: york
Zürich: turici
'''.strip().splitlines() for name in line.split(':')[1].split(',')}
# "St. Petersburg", "С.-Петербургъ", "Lugduni Batavorum", "Hagae-Comitum"
_TWO_WORDS = '|'.join(sorted((re.escape(name) for name in _CITY if ' ' in name), key=len, reverse=True))
_PLACE_WORD = re.compile(rf"(?<!\w)(?:{_TWO_WORDS})(?!\w)|(?<!\w)(?:с\.?[ -]{{0,2}}|st\.?[ -]{{1,2}})?[^\W\d_][\w-]{{2,}}|(?<!\w)n\.y")
# "Frankfurt am Main", "Halle a. d. S.", "Freiburg im Breisgau"
_CITY_ADDITION = r'(?:\s+(?:am|an der|a\.?\s?/?\s?[mo]\.?|a\.?\s?d\.?|im|i\.?\s?/?\s?b[r.]*)\s*(?:main|mayn|oder|saale|breisgau|preisgan|[so]\.)?)?'

_FIRST_NAMES = frozenset('''adalbert adam adelbert adolf adolph agnes albert albrecht aldous alexander alfred
alois aloys amalie andreas anna annette anton antonie arnold arthur artur august auguste balthasar benedikt
benno bernard bernhard berthold bertha bettina bruno carl caroline charles charlotte christian christiane christine
christof christoph clara clemens conrad cornelius daniel david detlev dietrich dorothea eberhard edgar edmund eduard
edward egon elisabeth elise emanuel emil emma engelbert erich ernst erwin eugen eva felix ferdinand florian franz
frederick friederike friedr friedrich fritz gabriel georg george gerhard gerhart gertrud gottfried gotthilf gotthold
gottlieb gottlob guido gustav hans harald hedwig heinr heinrich heinz helene henriette henry herbert hermann hieronymus
hugo ida ignaz immanuel isaak jacob jakob james jeremias joachim joh johann johanna johannes john jonathan josef
joseph josua julie julius jurgen justinus justus karl kaspar caspar katharina klaus konrad kurt lazarus leo leonhard
leonh leopold levin lorenz louis louise ludwig ludw luise lukas lydia malwida margarete maria marie martin mary matthias
max maximilian melchior michael moritz moriz nathan nikolaus nicolaus norbert oskar oscar oswald otto ottilie paul paula
peter philipp rainer ralph reinhard reinhold ricarda richard robert roderich rosa rudolf rudolph ruth samuel sebastian
siegfried siegmund sigmund sigismund simon sophie stefan stephan theodor therese thomas thomasius tileman tobias ulrich
ursula valentin victor viktor vincenz volkmar walter walther werner wilhelm wilhelmine wilh william willibald willy
wolf wolfgang

abraham adrian alan alice allan allen ambrose andrew ann anne anthony archibald arabella ben benjamin catherine christopher
colin cuthbert daphne dorothy ebenezer edith edmond edward edwin eleanor eliza elizabeth ellen emily eric ethel evelyn ezra
frances francis geoffrey gerald gilbert giles godfrey grace graham harriet harry helen herman hilaire horace horatio hugh
humphrey ian isaac isabella jack jane jean jerome joan joanna joe jonas jules kate katherine kenneth lawrence leigh leslie lewis
lucy luke mark matthew maurice michael miles nancy nathaniel nicholas noel oliver patrick percy peregrine philip ralph
raymond reginald reuben robin roger ronald rose rudyard rupert samson sarah sidney simeon stephen susan sydney
tom toby virginia vincent wilfred wilkie winston

achille adele adolphe adrien agathe aime alain alexandre alexis alphonse amedee anatole andre ange annie antoine
antonin apollinaire aristide armand arsene aurore auguste augustin barthelemy baptiste benoit bernardin blaise camille casimir
catulle celestin cesar charlotte claude clement colette constant denis desire diane dominique edgard edme edmee edouard elie eloi
emile etienne eugenie fabre felicite fernand francois francoise frederic gaston gedeon gerard germain germaine gilles guillaume
gustave guy hector henri hippolyte honore hubert hyacinthe isidore jacques jeanne jehan joachim jules laurent lazare
lucien ludovic madeleine marc marcel marguerite marius mathieu maxime michel nicolas octave olivier paulin philippe
pierre prosper rene romain sebastien stephane sylvain theodore theophile urbain victorien voltaire xavier yves

aulus aurelius caius caii cornelii flavius flavii gaius gaii gnaeus julii lucius lucii lucretius marcus marci publius
publii quintus quinti sextus sexti tiberius titus titi valerius valerii aulii iulius iohannes ioannes ioannis johannis iacobus
jacobus jacobi petrus petri paulus pauli guilielmus guilielmi guilelmus gulielmus gulielmi henricus henrici carolus caroli
fridericus friderici franciscus francisci antonius antonii georgius georgii gerardus gerardi hugonis josephus josephi
ludovicus ludovici immanuel immanuelis augustus augusti hermannus hermanni erasmus desiderius desiderii benedictus benedicti
benedicto christianus christiani christophorus theodorus theodori otho ottonis robertus roberti thomae justus
gothofredus godofredus godofredi bernardus bernardi philippus philippi michaelis nicolai aemilius aemilii emilius

alessandro andrea angelo antonio benedetto carlo cesare dante domenico enrico ercole ernesto ettore filippo francesco
gabriele galileo giacomo giambattista giordano giorgio giosue giovanni giulio giuseppe grazia guglielmo ippolito italo leonardo
lodovico lorenzo luca luigi marco matteo michelangelo niccolo paolo pietro silvio torquato ugo umberto vincenzo vittorio
diego federico fernando jorge jose juan lope luis manuel miguel pablo pedro ramon

александр александръ алексей алексеи алексея анна антон антонъ афанасий афанасии борис борисъ василий василии василия
владимир владимиръ всеволод гавриил гавриилъ георгий георгии григорий григории дмитрий дмитрии евгений евгении екатерина
иван иванъ ивана илья иосиф иосифъ константин константинъ лев левъ михаил михаилъ михаила михаило николай николаи
николая осип павел павелъ павла петр петръ петра семен сергей сергеи степан федор федоръ фьодор юрий яков яковъ
исаак максим максимъ марина владислав

αθανασιοσ αθανασιου αλεξανδροσ αλεξανδρου ανδρεασ ανδρεου ανδρονικου αναστασιου αντωνιοσ αντωνιου αριστειδησ αριστειδου
αριστοτελησ βασιλειοσ βασιλειου γεωργιοσ γεωργιου γρηγοριου δημητριοσ δημητριου διονυσιοσ διονυσιου εμμανουηλ θεοδωροσ
θεοδωρου ιωαννησ ιωαννου ιωσηφ κωνσταντινοσ κωνσταντινου μιχαηλ νικολαοσ νικολαου παναγιωτου παυλου πετρου σπυριδωνοσ
σπυριδων στεφανου σωκρατουσ χριστοφορου αδαμαντιου

אברהם אהרן אליהו אליעזר אלכסנדר ברוך גבריאל דוד זאב חיים יהודה יהושע יוסף יחיאל יחזקאל יעקב יצחק ישעיה ישראל
לוי מאיר מנחם מרדכי משה נחמן נחום נתן נפתלי עמנואל צבי רפאל שאול שלום שלמה שמואל שמעון שניאור'''.split())

_NUMBER = (r'(?:erste|zwe[iy]te|dritte|vierte|funfte|sechste|siebente|siebte|achte|neunte|zehnte|elfte|eilfte|'
           r'zwolfte|[a-z]+zehnte|[a-z]+zigste|letzte|\d{1,3}\.?|[ivxl]+\.)[rsnm]?')
# "first", "deuxième", "2e", "primus", "второе", "δεύτερος", "ראשון"
_ORDINAL = (r'(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|[a-z]+teenth|\d+(?:st|nd|rd|th|e|me|eme|-?[а-я]{1,2})?|'
            r'premiere?|deuxieme|seconde?|troisieme|quatrieme|cinquieme|sixieme|septieme|huitieme|neuvieme|dixieme|derniere?|'
            r'prim[aiu]\w?|secund\w+|terti\w+|quart\w+|quint\w+|sext\w+|septim\w+|octav\w+|alter\w?|ultim\w+|'
            r'перв\w+|втор\w+|трет\w+|четверт\w+|пят(?!н)\w+|шест\w+|седьм\w+|восьм\w+|девят\w+|десят\w+|'
            r'πρωτ\w+|δευτερ\w+|τριτ\w+|τεταρτ\w+|πεμπτ\w+|εκτ\w+|'
            r'ראשון|ראשונה|שני|שניה|שלישי\w?|רביעי\w?|חמישי\w?|[א-ת][\'"]?|[ivxlc]+)')
_EDITION = re.compile(
    rf'^(?:{_NUMBER}|neue|neueste|verbesserte|vermehrte|durchgesehene|wohlfeile|revised|new)\b.*'
    rf'\b(?:auf[li]a[gq]e|aufl|ausgabe|ausg|edition|tausend)\b|^\d+[.\s-]+.*\b(?:aufl|tausend)'
    rf"|^(?:the )?(?:{_ORDINAL}|nouvelle|revised|new|enlarged|nova|novissima|новое|νεα)[,\s](?:.*\s)?(?:edition|editio|издание|εκδοσισ)(?!\w)"
    r'|^edition (?:nouvelle|revue|corrigee|augmentee|originale|definitive|ornee|illustree)'
    rf'|^(?:editio|издание|εκδοσισ)\s(?:{_ORDINAL}|nova|novissima|emendat\w+|correct\w+|auctior|princeps|stereotyp\w*|новое|исправл\w+|νεα)(?!\w)'
    r'|^(?:מהדורה|הוצאה) (?:ראשונה|שני\w*|שלישי\w*|חדשה|חמישי\w*|רביעי\w*)$')
_VOLUME = re.compile(
    rf'^(?:{_NUMBER}\s*(?:und\s+\w+\s+)?(?:u?band|bd|t[hb]?e[il]+l|abt[hb]?eilung|lieferung|heft|buch|bandchen|jahrgang|half?te|volume)\b'
    r'|(?:band|t[hb]?eil|heft|jahrgang|lieferung|volume|vol\.?|bd\.?)\s+(?:[ivxl]+|\d+)\b'
    rf'|(?:tome?|tomus|volumen?|pars|partie|part|vol|t|томъ?|часть|ч|книга|выпускъ?|τομοσ|μεροσ|τευχοσ|חלק|כרך|ספר)[.,]?\s(?:the\s)?{_ORDINAL}\.?(?!\w)'
    rf'|{_ORDINAL}\s(?:tome|partie|volume|part|томъ?|часть|выпускъ?|τομοσ)(?!\w)'
    r'|(?:nr|nro|no)[.,]?\s?\d{1,4}$'
    r'|in (?:two|three|four|five|six|\w+) volumes|en (?:deux|trois|quatre) (?:volumes|parties|tomes))')
# "Ausgabe 1927": edition and year in one
_EDITION_OF_YEAR = re.compile(r'^(?:ausgabe|edition|издание)\s(?:vo[nm]\s|of\s|de\s)?(?:1[4-9]|20)\d\d$')
_BY = re.compile(r'^(?:v[o0ce][nxryu]|yon|ron|von herrn|vom verfasser|by|per|par|durch|verfasst von|verfasser|author|'
                 r'auct[ho]+re|authore|autore|avctore|di|da|door|сочинени[ея]|соч|составилъ?|υπο|συνταχθεν υπο|συγγραφεν υπο|מאת|מאתי|פון|חברו)[.:]?$')
_BY_PREFIX = re.compile(r'^(?:von|by|verfasst von|dargestellt von|geschrieben von|written by|par|pa[nk](?=\s+(?:M|Fr|J)\.?\s)|auctore|υπ[οό]|מאת|פון|соч(?:\.|инен[иі]е))\s+(?=\S)', re.I)
_WORK_OF = re.compile(r'\b(?:dargestellt|verfasst|entworfen|bearbeitet|ausgearbeitet|gesammelt|geordnet|erklart|erlautert|'
                      r'beschrieben|erzahlt|zusammengestellt|written|vorgetragen|abgehandelt|'
                      r'ecrite?|composee?|redigee?|recueillis?|compiled|collected|drawn up)(?:\s+(?:von|by|par))?[.:]?$|(?<!\w)(?:сочинено|сочиненна\w+)$')
_EDITOR = re.compile(r'\b(?:herausg\w*|heransg\w*|hrsg|hg|redigi?e?rt|edited|redaction|redaktion|editor|besorgt|'
                     r'publiee?s? (?:par|avec|sous|d.apres)|editee?s? par|sous la direction|annotee?s? par|edidit|edidervnt|ediderunt|edente|edita|recensuit|'
                     r'recognovit|curavit|curante|cura|ex recensione|recensione|instruxit|illustravit|под редакци\w+|подъ редакци\w+|подъ? ред|'
                     r'издалъ?|изданн\w+|εκδιδοντοσ|εκδοθεν|εκδιδεται|επιμελεια)\b|(?<!\w)(?:הוציא לאור|יצא לאור|ערוך)')
_TRANSLATOR = re.compile(r'\b(?:[ub]+bersetzt|ubersetzung|ubertragen|verteutscht|verdeutscht|translated|englished|done into english|nachgedichtet|tradui\w+|traduction|traducteur|'
                         r'interprete|latine reddidit|vertit|convertit|latine versa|перевелъ?|перевод\w*|переведен\w+|μεταφρα\w+|μεταφραστησ)\b|(?<!\w)(?:תרגום|מתורגם|נעתק)'
                         r'|^aus dem \w+(?:schen|n)\b.*\bvon\b|^in[s\']* deutsche\b')
_CREDENTIAL = re.compile(
    r'\b(?:pro[fps]\w{0,4}ss?[eo]r\w*|prof\.|mit[gs]lied\w*|doctor|doktor|director|direktor|bibliothekar|custos|pastor|prediger|'
    r'pfarrer|lehrer|\w*rath|universitat|univerfitat|akademie|gymnasium|ritter|ordentl\w*|ausserordentl\w*|privatdocent|hofrath|'
    r'fellow|member of|author of|late (?:of|rector|professor|fellow)|master of arts|barrister|rector of|vicar of|chaplain|esq|f\.r\.s|m\.a\.|'
    r'professeur|membre de|docteur|chevalier|conseiller|avocat au|bibliothecaire|ancien (?:eleve|professeur|ministre)|de l.academie|de l.institut|auteur d\w*|'
    r'doctoris|academi\w+ \w+ soci\w+|philosophiae doctor\w*|p\. ?p\. ?o|профессор\w*|академик\w*|член\w*|доктор\w*|действительн\w+|'
    r'καθηγητ\w+|διδακτορ\w+|αρχιμανδριτ\w+|διευθυντ\w+|'
    r'gesellschaft der|arzt)\b|^o\.\s?[oo0]?\.?\s?pro')
_EQUIPMENT = re.compile(r'^(?:mit|nebst|with|avec|orne|illustree?|cum|accedit|accedunt|accesserunt|съ|с|μετα)\s.*(?:planches|gravures|cartes|notes|'
                        r'figures|privilege|vignettes|tabul|figuris|privilegio|indic|engravings|plates|maps|woodcuts|рисунк|портрет|карт|чертеж|εικον|πιναχ|πινακ|abb[il]+dung|tafel|karte|kupfer|holzschnitt|figuren|illustration|portrait|'
                        r'bildnis|plan[e ]|steindruck|titelbild|privileg|freiheit|frey?heit|approbation|vorwort|vorrede|register)')
_PRINTER = re.compile(r'\b(?:ged[r]?ruckt|druck|drnck|printed|buchdruckerei|officin|'
                      r'imprime|imprimerie|typis|typogr\w*|impress\w+|типограф\w+|тип|печатано|τυποισ|τυπογραφει\w+)\b|(?<!\w)ב?[דר]פוס|נדפס')
_PRINTED_FOR = re.compile(r'\bprinted (?:and sold )?for\b|\bs[uv]mp?tib[uv]s\b|\bimpensis\b|\bprostant\b')
_PUBLISHER = re.compile(
    r'\b(?:\w*ver[li]ag\w*|buchhandl\w*|\w*buchh\b|\w+buchhandlung\w*|\w*grosshandlung|g\.m\.b\.h|\w*commission\w*|publish\w*|\w+presse?|press|'
    r'typographisch\w*|comptoir|industrie-?comptoir|gedruckt|druck|verein\w*|(?:&|and|et) (?:sohn|co|sons?|comp|cie|fils|brothers|filium|filios|soc)\w*|'
    r'librair\w+|libraires?|editeurs?|imprim\w+|freres|printed|sold by|bros|brothers|apud|s[uv]mp?tib[uv]s|sumptu|typis|impensis|prostant|excudebat|ex officina|in officina|'
    r'in aedibus|formis|in bibliopolio|типограф\w+|тип|издани[ея]|издательств\w*|книгоиздательств\w*|изд|товариществ\w*|печатано|τυποισ|τυπογραφει\w+|εκδοτ\w+|'
    r'βιβλιοπωλει\w+)\b|(?:^|\s)chez\s|(?<!\w)(?:ב?[דר]פוס|נדפס|הוצאת|פארלאג|פערלאג|פֿארלאג)(?!\w)'
    r'|^(?:be[iy]|bev|dey|ben)\s+(?:[a-z]\.?\s?){0,3}[a-z]{3,}')
_ADDRESS = re.compile(r'\b(?:strasse|street|str\.|no\.|nro\.|adresse|zweigniederlass\w*|unter den linden|strand|holborn|piccadilly|paternoster|'
                      r'cheapside|broadway|churchyard|rue|quai|boulevard|place|passage)\b')
# "Postfach 247", "Telefon: 3404, 3405"
_CONTACT_WORDS = ('postfach', 'telefon', 'telephon', 'fernsprecher', 'fernruf', 'postscheckkonto', 'telephone', 'telegramm-adresse')
# "G. m. b. H." at the end of a line, also misread: "<.m.b.H.", "c. m. h. H."
_LIMITED = re.compile(r'(?<=[^\W\d_]{4})[\s,.]+(?:[^\s\d,.]{1,2}[.,]\s?)m\.\s?[bhpu]\.\s?[HKhn]\.?$|(?<=[^\W\d_]{4})[\s,]+g\.?\s?m\.?\s?b\.?\s?h\.?$', re.I)
_NOISE = re.compile(r'digiti[sz]ed|g[o0]+gle|loogle|internet archive|\blibrary\b|university.?of|ex libris|bibliotheca')
_CONNECTING = frozenset(  # a line ending or starting with one of these goes on
    'der die das des dem den ein eine einer eines und oder in im zu zum zur fur von vom nach uber unter durch an am auf '
    'aus bei beim mit seine seinen ihre ihrer ihren the of and a for in on to with u. sowie wie auch dessen deren sein '
    'or from by his her their its an being which into between during '
    'de du la le les l et ou en dans sur pour avec au aux un une par sous depuis jusqu a '
    'in de ex ad ac atque cum sive seu ab e pro per di del della dei il e '
    'и в въ о об объ с съ к къ на по за от отъ до из изъ для или при у его ея их '
    'και του τησ των το τον την τα η ο οι αι εισ εκ εξ εν απο μετα περι προσ κατα τω τη υπο '
    'של על עם או את אל פי ועל'.split())
_SUBTITLE = re.compile(r'^(?:oder|nebst|enthaltend\w*|worin\w*|ein(?:e)?\s|roman\b|novelle|erzahlung|gedichte\b|vortrag|drama|\w+s drama|'
                       r'schauspiel|lustspiel|trauerspiel|beitrag|handbuch fur|auswahl|proben|verzeichni|einfuhrung|sammlung|zugleich|'
                       r'nachrichten|versuch|abriss|bis zum|bis zur|welche[mrns]?\b|quellen|in ihrem|in verbindung|unter mitwirkung|mit\s|'
                       r'or,|or the|being|containing|consisting|a (?:novel|tale|romance|poem|story|comedy|tragedy|play|study|history of the)\b|comedie|tragedie|drame|poeme|'
                       r'recueil|contenant|precedee?|suivie?\b|ou (?:l|le|la|les|recherches|histoire)\b|(?:sive|seu)\b|или\s|содержащ|повесть|романъ|комедия|драма|ητοι|εγχειριδιον|in quo|in qua|quibus)')
_SERIES = re.compile(r'\b(?:bibliothek|sammlung|collection|series|library|classics|beitrage zur|monographien|schriften der|bibliotheque|библиотека|βιβλιοθηκη)\b')

_ROMAN = re.compile(r'^m[mdclxvi]{3,}$')
_YEAR = re.compile(r'(?<![\d.])(1[4-9]\d\d|20[0-4]\d)(?!\d)')
# Titles before a name: "Dr. phil. W. Koner", "Geh. Reg.-Rat Dr. A. Miethe"
_NAME_TITLES = re.compile(
    r"^(?:(?:geh\w*\.?|reg\.?[-\s]?rat\w*|med\w*\.?[-\s]?rat\w*|hofrat\w*|d[*'°ra][.,]?|df\.|dr,|dk\.?|du\.|d\.(?=\s?(?:dr|[a-z]{3,}))|"
    r'prof\w*\.?|jur\.|phil\.|med\.|theol\.|hrn?\.?|herrn?|freiherrn?|weiland|weil\.|lic\.|mag\.|m\.(?=\s?[a-z]{4,})|sir(?=\s)|the late|the rev\.?|the right hon\.?|rev\.|(?:lord|lady|captain)(?=\s)|capt\.|'
    r"(?:mr|mrs|mme|mlle|mm)(?:\.|(?=\s))|m\.(?!\s?[a-z]\.)|le p\.|le r\. ?p\.|messire|monsieur|madame|l['’]abbe|l['’]abbé|(?:le|m\. le) (?:comte|baron|marquis|chevalier|docteur|dr\.?)|"
    r'г-на|г-жи|г\.|проф\.|академика|д-ра|ר[\'׳]|רבי|רבינו|הרב|de[nm](?=\s))\s*)+', re.I)
_PARTICLES = frozenset('von van de der den zu zur vom und u. & of la le du des di y im и και et and'.split())


# --- Helpers -------------------------------------------------------------------

def _tidy(text: str) -> str:
    """Remove what the recognition adds around a text (stains, rules)."""
    text = re.sub(r'\s+([,.;:!?])', r'\1', text)
    text = re.sub(r'(?<=[a-zäöüß])\.(?=[A-ZÄÖÜ][a-zäöü])', '. ', text)
    text = re.sub(r'^(?:[^\w„“"»(]|_)+', '', text)
    return re.sub(r'[\s,;:/|*=~^_<>„»«©\[\]\\–—-]+$', '', text).strip()


def _drop_stop(text: str) -> str:
    """'Geschichte der Kirche.' -> without the full stop; 'u. s. w.' keeps it."""
    return re.sub(r'(?<=\w{4})\.$', '', text)


def _normal_case(text: str, title: bool) -> str:
    """'GESCHICHTE DER RÖMISCHEN KIRCHE' -> 'Geschichte der römischen Kirche'."""
    letters = [c for c in text if c.isalpha()]
    whole = len(letters) >= 4 and sum(c.isupper() for c in letters) >= 0.8 * len(letters)
    if not whole and not title:
        return text
    words = text.split()
    result = []
    for i, word in enumerate(words):
        plain = _plain(word.strip('.,;:()'))
        # Single capitalised lines between others: "Bayerische / SAGEN UND BRÄUCHE"
        if not whole and not ((len(plain) > 2 or i and len(plain) == 2 and plain in _CONNECTING) and word.isupper() and not re.fullmatch(r'[ivxlcdm]+', plain)):
            result.append(word)
            continue
        small = plain in _CONNECTING if title else plain in _PARTICLES
        followed = title and i + 1 < len(words) and _plain(words[i + 1]) not in _CONNECTING
        adjective = followed and re.search(r'(?:isch|lich)e[nrsm]?$', plain) or (
            followed and i and _plain(words[i - 1]) in _CONNECTING
            and re.search(r'(?:ig|sam|bar|haft|er|st|t)e[nrsm]?$', plain))
        if i and (small or adjective):
            result.append(word.lower())
        elif re.fullmatch(r'(?:[^\W\d_]\.)+', word) or plain != 'i' and re.fullmatch(r'x{0,3}(?:ix|iv|v?i{0,3})', plain):
            result.append(word)
        else:
            result.append(_capital(word, first=not i))
    return ' '.join(result)


def _capital(word: str, first: bool) -> str:
    """'KIRCHE' -> 'Kirche', "D'ALEMBERT" -> "d'Alembert", "LEO’S" -> "Leo’s"."""
    def change(match):
        before, mark, after = match.groups()
        if not mark:
            return before.capitalize()
        if len(before) > 1:
            return before.capitalize() + mark + after.lower()
        small = before in 'dlDL' and not first
        return (before.lower() if small else before.upper()) + mark + (after.lower() if _plain(after) in _CONNECTING else after.capitalize())
    return re.sub(r"([^\W\d_]+)(?:(['’])([^\W\d_]+))?", change, word)


def _sentence(edition: str) -> str:
    """'ZWEITE UMGEARBEITETE AUFLAGE' -> 'Zweite umgearbeitete Auflage'."""
    if edition != edition.upper():
        return edition
    words = [w if re.search(r'^(?:auf|aus|abb|tau)', _plain(w)) else w.lower() for w in _normal_case(edition, title=True).split()]
    return words[0].capitalize() + ' ' + ' '.join(words[1:])


def _join(texts: list[str]) -> str:
    return clean_text('\n'.join(texts))


def _cities(text: str) -> list[tuple[int, int, str]]:
    """Places named in the line: ``(start, end, name as printed)``."""
    plain = _plain(text)
    if len(plain) != len(text):      # ß -> ss moved the positions
        text = text.replace('ß', 'ss')
        plain = _plain(text)
    if len(plain) != len(text):
        return []
    found = []
    for match in _PLACE_WORD.finditer(plain):
        word = match.group(0)
        name = _CITY.get(word)
        if name is None and re.match(r'(?:с|st)\W+', word):        # "С.-Петербургъ"
            name = _CITY.get(re.sub(r'^\w+\W+', '', word))
        if name is None and len(word) >= 6 and not match.start():
            close = get_close_matches(word, _CITY, n=1, cutoff=0.86)
            name = _CITY[close[0]] if close else None
        if name is None:
            continue
        addition = re.match(_CITY_ADDITION, plain[match.end():])
        end = match.end() + (addition.end() if addition else 0)
        extra = text[match.end():end].strip()
        extra = re.sub(r'(?i)preisgan', 'Breisgau', extra)
        if extra.isupper():
            extra = ' '.join(w.lower() if _plain(w) in ('am', 'an', 'der', 'im') else w.capitalize() for w in extra.split())
        found.append((match.start(), end, f'{name} {extra}'.strip()))
    return found


def _year(text: str, latest: int) -> int | None:
    """The last year in the line, also as "1 8 2 6", "I806" or MDCCCXXVI."""
    if re.search(r'\d{3}\s*[—–-]+\s*\d{3}', text):
        return None     # "1574 — 1623": the period the book is about
    compact = re.sub(r'(?<=\d)[ .](?=\d)', '', text) if re.fullmatch(r'[\d\s.,]+', text) else text
    compact = re.sub(r'(?<!\w)[IlJı](?=[5-9]\d\d\b)', '1', compact)
    years = [int(y) for y in _YEAR.findall(compact) if int(y) <= latest]
    if years:
        return years[-1]
    hebrew = _hebrew_year(text)
    if hebrew:
        return hebrew if hebrew <= latest else None
    # "MDCCCXXVI.", "Anno M DCC XX", "OXONII, MDCCCXLVIII"
    roman = re.search(r'(?:^|[\s,.:])(m[\s.,]*(?:[mdclxvi][\s.,]*){3,})$', _plain(text))
    roman = re.sub(r'[\s.,]', '', roman.group(1)) if roman else ''
    if _ROMAN.match(roman):
        values = [{'m': 1000, 'd': 500, 'c': 100, 'l': 50, 'x': 10, 'v': 5, 'i': 1}[c] for c in roman]
        year = sum(-v if v < max(values[i + 1:], default=0) else v for i, v in enumerate(values))
        if 1450 <= year <= latest:
            return year
    return None


_HEBREW = re.compile(r'[א-ת]')
_OTHER_LETTERS = re.compile('[\u0370-\u052f\u0590-\u05ff\u1f00-\u1fff]')


def _hebrew_year(text: str) -> int | None:
    """'שנת תרל״ה לפ״ק' (635 of the sixth millennium) -> 1875."""
    match = re.search(r'שנת\s+(ת[א-ת"\'׳״]{1,6})(?![א-ת])|(?<![א-ת])(ת[א-ת"\'׳״]{1,6})\s+לפ', text)
    letters = re.sub(r'\W', '', (match.group(1) or match.group(2)) if match else '')
    values = [dict(zip('אבגדהוזחטיכלמנסעפצקרשתךםןףץ',
                       (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 200, 300, 400, 20, 40, 50, 80, 90)))[c]
              for c in letters]
    if len(values) < 2 or values != sorted(values, reverse=True):
        return None         # a verse whose letters add up to the year
    return 1240 + sum(values)


def _person(text: str) -> str:
    """The name in 'Dr. JOSEPH LANGEN, Professor in Bonn' – or ''."""
    text = _BY_PREFIX.sub('', _tidy(text))
    text = _NAME_TITLES.sub('', text)
    text = re.split(r',|;|\(|\bProf|\baus\b|\bin\b|\bde l[\'’](?:Acad|Inst)', text)[0]
    text = re.sub(r'\.(?=[^\W\d_]{3}|[A-ZÄÖÜ]\.)', '. ', _tidy(text))
    text = _drop_stop(_normal_case(text, title=False))
    words = text.split()
    if words and _plain(words[0]) not in _FIRST_NAMES and len(words[0]) >= 5 and len(words) > 1:
        close = get_close_matches(_plain(words[0]), _FIRST_NAMES, n=1, cutoff=0.82)     # "lOSEPH", "ammanuel"
        # "Gustavo" is no misread "Gustav", but another language.
        ending = close and re.search(r'(?:us|is|[aeio])$', _plain(words[0])) and not re.search(r'(?:us|is|[aeio])$', close[0])
        if close and not ending and not words[0].endswith('.'):
            words[0] = close[0].capitalize()
            text = ' '.join(words)
    if _HEBREW.search(text):        # no capitals that tell a name from other words
        known = next((i for i, w in enumerate(words[:3]) if w in _FIRST_NAMES), None)
        if known is None:
            return ''
        words = words[known:known + 4]
        text = ' '.join(words)
    names = [w for w in words if _plain(w) not in _PARTICLES]
    if not 1 <= len(names) <= 5 or len(words) > 8 or len(text) > 70 or re.search(r'\d', text):
        return ''
    if not any(len(re.sub(r'\W', '', w)) >= 3 for w in names):
        return ''
    if _CREDENTIAL.match(_plain(text)):         # "Fellow of Trinity College"
        return ''
    if any(w[0].islower() for w in names if not re.match(r"[dl]['’]", w)):
        return ''
    return text


def _named_by(text: str) -> str:
    """The name in "Par M. DE LA CONDAMINE", with everything in one line."""
    if not _BY_PREFIX.match(text):
        return ''
    rest = _BY_PREFIX.sub('', text)
    name = re.split(r'[,;(]', rest)[0]
    clear = _NAME_TITLES.match(rest) or name.isupper() and len(name) >= 6
    return _sure_person(text) or (_person(text) if clear else '')


def _sure_person(text: str) -> str:
    """A name that is recognisable without "von" before it."""
    if _VOLUME.search(_plain(text)) or _EDITION.search(_plain(text)):
        return ''
    name = _person(text)
    parts = re.split(r'[\s.]+', name)
    words = [_plain(p) for p in parts if p]
    if len(words) < 2 or any(w in _CONNECTING and w not in _PARTICLES for w in words):
        return ''
    initials = re.match(r'(?:[^\W\d_]\.[\s-]?)+(?:d[eu] (?:la )?)?[^\W\d_]{3,}', name)
    return name if initials or words[0] in _FIRST_NAMES and len(words) <= 4 else ''


def _publisher_name(text: str) -> str:
    """'VERLAG VON MAX COHEN & SOHN (FR. COHEN)' -> 'Max Cohen & Sohn'."""
    text = re.sub(r'^\W*[©®€]\.?\s', 'S. ', text)      # a Fraktur S
    text = re.sub(r'\(.*$|[,;]\s*(?:\d|N[or]o?\.).*$|;.*$', '', _tidy(text))
    parts = re.split(r',\s*', text)         # "John Murray, Albemarle Street"
    address = next((i for i, part in enumerate(parts) if i and _ADDRESS.search(_plain(part))), len(parts))
    text = ', '.join(parts[:address])
    text = _YEAR.sub('', text)
    cities = _cities(text)
    if cities and cities[0][0] <= 1 and len(text) - cities[0][1] > 5:      # "Braunschweig. Verlag von …"
        text = text[cities[0][1]:].lstrip(' .,:;')
    text = re.sub(r"(?i)^(?:(?:herausgegeben|ged[r]?ruckt|druck|auf kosten|printed|im|in|kommissions-?|commissions-?)\s*(?:und|u\.|&|and)?\s*)?"
                  r"(?:(?:selbst)?verlage?|commission|eigenthum)?[.\s]*(?:\b(?:von|vom|der|des|bei|bey|bev|dey|ben|by|for|für|the)\b\s*)*"
                  r"(?:den\s+)?", '', text, count=1)
    text = re.sub(r"(?i)^(?:(?:printed|published)?\s*(?:(?:and\s+)?[fs]old\s+)?(?:and\s+)?(?:for|by)\b|(?:[àa] paris,?\s*)?chez|apud|prostant|(?:s[uv]mp?tib[uv]s|impensis|typis|formis|(?:ex|in)\s+(?:officina|aedibus)|et|ac)"
                  r"(?:\s+(?:sumptibus|impensis|typis|formis|et|ac))*|excudebat|τ[υύ]ποις|εκ του τυπογραφε[ιί]ου|נדפס)\s+(?:the\s+)?", '', text, count=1)
    text = re.sub(r'(?i)^въ?\s+типограф\w+', 'Типографія' if re.search('[іѣъ]', text.lower()) else 'Типография', text)
    text = re.sub(r'^ב?[דר]פוס', 'דפוס', text)
    text = re.sub(r"(?i)[,.]?\s+(?:(?:imprimeurs?|libraires?|[ée]diteurs?|publishers?|booksellers?|издатель)(?:\s*[-–,]\s*|\s+et\s+|\s+and\s+)?)+(?:\s+d[eu]\s.*)?\.?$", '', text)
    # The place at the end: "im Insel-Verlag zu Leipzig", "Piper, München"
    for start, end, _name in reversed(_cities(text)):
        if start > 3 and not re.sub(r'[\s.,]', '', text[end:]):
            text = re.sub(r'(?i)[\s,]*(?:\b(?:in|zu)\b)?[\s,]*$', '', text[:start])
    text = _normal_case(_tidy(text), title=False)
    text = re.sub(r',\s*Verlag$|(?<=[Vv]erlag)e\b|(?<=\w{4})\.+$', '', text)
    text = re.sub(r"(?i)(sch)en(?=\s+\w*(?:buch|verlag|hof|universit|soc))", r'\1e', text)
    return _drop_stop(text)


# --- Analysis ------------------------------------------------------------------

class _Line:
    def __init__(self, index: int, raw: dict):
        self.index = index
        self.text = _tidy(clean_text(str(raw.get('text') or ''))[:MAX_LINE_LENGTH])
        self.comma = str(raw.get('text') or '').rstrip().endswith(',')
        hebrew = len(_HEBREW.findall(self.text))
        if hebrew and hebrew > len(re.findall(r'[A-Za-z]', self.text)):     # misread words between Hebrew ones
            self.text = _tidy(' '.join(re.sub(r'\S*[A-Za-z|\[\]]\S*', '', self.text).split()))
        # "v o n" and "H a n d b u c h": spaced words that were not closed up
        if re.fullmatch(r'(?:[^\W\d_] ){2,}[^\W\d_][.,]?', self.text):
            self.text = self.text.replace(' ', '')
        self.text = re.sub(r'(?<=[a-zäöüß]{2})(?=[A-ZÄÖÜ][a-zäöü]{2})', ' ', self.text)     # "DasBuchJesaia"
        self.text = re.sub(r'^fl\.\s(?=([^\W\d_]+))', lambda m: 'H. ' if _plain(m.group(1)) in _FIRST_NAMES else m.group(0), self.text)
        self.text = _LIMITED.sub(', G.m.b.H.', self.text)
        self.plain = _plain(self.text).strip(' .,:;')
        self.height = _number(raw.get('height'))
        self.confidence = _number(raw.get('confidence'), 100)
        letters = re.findall(r'[^\W\d_]{2,}', self.text)
        self.letters = sum(map(len, letters))
        self.cities = _cities(self.text)

    def contact(self) -> bool:
        """Post box and telephone numbers of the publisher."""
        words = re.findall(r'[^\W\d_][\w-]*', self.plain)
        return bool(words) and bool(re.search(r'\d', self.plain)) and len(words) <= 4 \
            and bool(get_close_matches(words[0], _CONTACT_WORDS, n=1, cutoff=0.75))

    def usable(self) -> bool:
        if _NOISE.search(self.plain):
            return False
        if re.search(r'\d{4}', self.text) or self.cities or _year(self.text, 2100):
            return self.confidence >= 30
        if re.fullmatch(r'(?:nr|nro|no)\W{0,2}\d{1,4}', self.plain):
            return self.confidence >= 60
        if self.plain in _CONNECTING or _BY.match(self.plain):
            return self.confidence >= (40 if _BY.match(self.plain) else 80 if len(self.plain) < 3 else 60)
        dense = self.letters >= 0.5 * len(self.text.replace(' ', ''))
        least = 30 if self.letters >= 12 else 55 if self.letters >= 4 else 85
        return dense and self.letters >= 2 and self.confidence >= least


def _number(value, default: float = 0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if 0 <= number < 100000 else default


def analyse(raw_lines, *, latest_year: int | None = None) -> dict:
    latest = latest_year or date.today().year + 1
    lines = [_Line(i, raw) for i, raw in enumerate(raw_lines[:MAX_LINES]) if isinstance(raw, dict)]
    contacts = {i for i, line in enumerate(lines) if line.contact()}
    # "Donlach 247" beside "Telefon: 3404" is the post box
    contacts |= {i for i, line in enumerate(lines) if contacts & {i - 1, i + 1} and re.fullmatch(r'[^\W\d_]+ \d{1,5}', line.plain)}
    lines = [line for i, line in enumerate(lines) if line.text and i not in contacts and line.usable()]
    result: dict = {}

    def put(attribute: str, value: str, used: list[_Line]) -> None:
        if value and attribute not in result:
            result[attribute] = {'value': value, 'lines': [line.index for line in used]}

    if not lines:
        return result
    foot = _imprint(lines, latest, put)
    body = lines[:foot]
    persons = _persons(body, put)
    _title(body, persons, put)
    of_year = next((line for line in body if _EDITION_OF_YEAR.search(line.plain)), None)
    if of_year:
        put('year', str(_year(of_year.text, latest) or ''), [of_year])
    return result


def _imprint(lines: list[_Line], latest: int, put) -> int:
    """Place, publisher and year at the foot; returns where the foot starts."""
    count = len(lines)
    start = count
    # The foot begins with the first line of the lower part that names a place
    # or a publisher and is followed by nothing but such lines.
    for i in range(count - 1, max(0, count // 3) - 1, -1):
        line = lines[i]
        words = len(line.text.split())
        place = line.cities and line.cities[0][0] <= 3 and words <= 6 and not _CREDENTIAL.search(line.plain)
        firm = _PUBLISHER.search(line.plain) and not _EDITOR.search(line.plain) and not _CREDENTIAL.search(line.plain) \
            and not _BY_PREFIX.match(line.plain) and not _EDITION.search(line.plain) and words <= 12
        if place or firm:
            if i and _BY.match(lines[i - 1].plain):
                break       # "von / Karl Verlag"
            start = i
        elif _EDITION.search(line.plain) or _VOLUME.search(line.plain) or _EQUIPMENT.search(line.plain) or _BY.match(line.plain) \
                or _EDITOR.search(line.plain):
            if start < count:
                break
        elif start < count and i < start - 3:
            break
    # "H. Otto Spangenberg / Röhrengroßhandlung": the company stands above its trade.
    company = None
    if 0 < start < count and re.fullmatch(r'\w+grosshandlung', lines[start].plain) \
            and lines[start - 1].height > 1.3 * lines[start].height:
        start -= 1
        company = lines[start]
    foot = lines[start:]

    # The year stands alone or after the place; the lowest one counts.
    years = [(line, _year(line.text, latest)) for line in lines[max(0, start - 3):]] if foot else \
        [(line, _year(line.text, latest)) for line in lines[count // 2:] if len(line.text) <= 14]
    if any(year and line in foot for line, year in years):
        years = [entry for entry in years if entry[0] in foot]
    years = [(line, year) for line, year in years if year and not _EDITION.search(line.plain)]
    alone = [entry for entry in years if len(entry[0].text) <= 12]
    if years:
        line, year = (alone or years)[-1]
        put('year', str(year), [line])
        if start == count:
            start = lines.index(line)
    if not foot:
        return start

    for line in foot:
        if not line.cities or _ADDRESS.search(line.plain):
            continue
        first = line.cities[0]
        names = [first[2]]
        for previous, city in zip(line.cities, line.cities[1:]):
            between = _plain(line.text.replace('ß', 'ss')[previous[1]:city[0]]).strip(' .,;:&')
            if between in ('und', 'u', '', 'and', '-'):
                names.append(city[2])
        put('place', ' und '.join(names) if len(names) == 2 else ', '.join(names), [line])
        break

    def only_place(line):
        rest = line.text[line.cities[-1][1]:] if line.cities and line.cities[0][0] <= 3 else line.text
        return len(re.findall(r'[^\W\d_]', rest)) < 5

    firms = [line for line in foot if not only_place(line) and 'eigent' not in line.plain
             and (_PUBLISHER.search(line.plain) or _EDITOR.search(line.plain)) and not re.search(r'(?:edited by|par|von)$', line.plain)]
    best = [line for line in firms if not _PRINTER.search(line.plain) or 'verlag' in line.plain
            or _PRINTED_FOR.search(line.plain)] or firms
    if not best:   # "Christian Kaiser" below the place
        best = [line for line in foot if not only_place(line) and not _ADDRESS.search(line.plain.split(',')[0])
                and 'eigent' not in line.plain and line.letters >= 5 and not _EDITION.search(line.plain) and line.confidence >= 60]
    if company and not _PUBLISHER.search(company.plain):
        best = [company, *best]
    for line in best:
        name = _publisher_name(line.text.split(',')[0] if line is company and 'G.m.b.H.' not in line.text else line.text)
        if re.search(r'(?:published|printed|sold) (?:by|for)$', line.plain) and line is not foot[-1]:
            line = foot[foot.index(line) + 1]
            name = _publisher_name(line.text)
        if len(re.findall(r'[^\W\d_]', name)) >= 3 and not re.fullmatch(r'[mdclxvi\s.]+|издани[ея]|печатано|impressum|typis|(?:published|printed|sold) (?:by|for)', _plain(name)):
            put('publisher', name, [line])
            break
    return start


def _name_after(body: list[_Line], i: int) -> tuple[str, list[_Line]]:
    """The name that follows a "von" or "herausgegeben von" in line ``i``."""
    inline = re.search(r'(?i)(?<!\w)(?:von|by|par|recensuit|edidit|curante|(?:ex )?recensione|редакц\w+|перевод\w*|издал\w*|υπ[οό]|επιμελε[ιί]α|מאת)\s+(.+)$',
                       body[i].text)
    if inline and not _plain(inline.group(1)) in _CONNECTING:
        name = _person(inline.group(1))
        if name:
            return name, [body[i]]
    for line in body[i + 1:i + 4]:
        if _BY.match(line.plain) or line.plain in _CONNECTING:
            continue
        name = _person(line.text)
        if name and not _VOLUME.search(line.plain) and not _EDITION.search(line.plain):
            return name, [line]
        if line.letters > 10:
            break
    return '', []


def _persons(body: list[_Line], put) -> list[tuple[int, str]]:
    """Author, editor, translator. Returns ``(position, role)`` of the lines
    where the title cannot go on."""
    marks: list[tuple[int, str]] = []
    open_marks: set[int] = set()     # those without a name
    appendix = False       # "Nebst einem Anhang … von …" names someone else
    done_until = -1
    for i, line in enumerate(body):
        if i <= done_until:
            continue
        if re.match(r'(?:nebst|mit) (?:einem|einer) (?:anhang|vorwort|vorrede|einleitung|nach)', line.plain) and marks:
            appendix = True
        role = None
        if _EDITOR.search(line.plain):
            role = 'editor'
        elif _TRANSLATOR.search(line.plain):
            # "Übersetzt und erklärt von" is the work of a commentator.
            role = 'authors' if re.search(r'erklart|erlautert|bearbeitet', line.plain) else 'translator'
        elif _BY.match(line.plain) or _WORK_OF.search(line.plain):
            role = 'authors'
        elif _named_by(line.text):
            role = 'authors'
        if role is None:
            continue
        if _BY.match(line.plain) and marks and marks[-1][1] != 'authors' and marks[-1][0] in open_marks and i - marks[-1][0] <= 3:
            role = marks[-1][1]     # "Literally translated, with a commentary, / … / by"
        # "Herausgegeben / von / Karl Müllenhoff"
        name, used = _name_after(body, i)
        if not name:
            if role != 'authors':
                marks.append((i, role))
                open_marks.add(i)
            continue
        marks.append((i, role))
        done_until = body.index(used[0])
        if role == 'translator' or appendix:
            continue
        put(role, name, used)

    if not any(role == 'authors' for _i, role in marks):
        # The name stands above or below the title without "von".
        for i, line in enumerate(body):
            if any(used <= i for used, _role in marks):
                break
            name = _sure_person(line.text)
            if _HEBREW.search(name) and (i > 1 or len(name.split()) > 3):
                continue
            if name and not _SUBTITLE.match(line.plain):
                following = body[i + 1].plain.split()[:1] if i + 1 < len(body) else []
                if not i and re.search(r'[a-z]{4,}s$', name) and name.split()[-1].lower() not in _FIRST_NAMES \
                        and following and following[0] not in _CONNECTING:
                    name = name[:-1]        # "Paul Flemings / Lateinische Gedichte"
                put('authors', name, [line])
                marks.append((i, 'authors'))
                break
    return sorted(marks)


def _is_edition(line: _Line) -> bool:
    return bool(_EDITION.search(line.plain) or _EDITION_OF_YEAR.search(line.plain))


def _title(body: list[_Line], persons: list[tuple[int, str]], put) -> None:
    edition = next((line for line in body if _is_edition(line)), None)
    if edition:
        text = edition.text
        put('edition', _drop_stop(_sentence(text)), [edition])
    volume = next((line for line in body if _VOLUME.search(line.plain)), None)
    if volume:
        text = re.sub(r'(?i)\bübt?and\b', 'Band', volume.text)       # Fraktur B
        text = re.sub(r'(?i)^(n(?:r|ro|o)\W*\d+)\.$', r'\1', text)
        put('volume', _drop_stop(_normal_case(text, title=True)), [volume])

    ends = {i for i, _role in persons}
    named = set()
    for i, _role in persons:           # the names themselves are no title
        named.update(range(i, min(len(body), i + 1)))
    blocks: list[list[_Line]] = [[]]
    after_author = False
    skip = 0
    for i, line in enumerate(body):
        stop = i in ends or _is_edition(line) or _VOLUME.search(line.plain) or _EQUIPMENT.search(line.plain) \
            or _BY.match(line.plain) or _WORK_OF.search(line.plain)
        if stop:
            if blocks[-1]:
                blocks.append([])
            skip = 3 if i in ends and _name_after(body, i)[0] and (_BY.match(line.plain) or _EDITOR.search(line.plain)
                                                                or _TRANSLATOR.search(line.plain) or _WORK_OF.search(line.plain)) else 0
            if (i, 'authors') in persons and any(blocks[:-1]):
                after_author = True
            continue
        if after_author:
            break
        if line.letters < 2:
            continue
        if skip and (_person(line.text) or _CREDENTIAL.search(line.plain)):
            skip -= 1
            continue
        skip = 0
        if _CREDENTIAL.search(line.plain) and (not blocks[-1] or i - 1 in ends):
            continue
        blocks[-1].append(line)
    blocks = [b for b in blocks if sum(line.letters for line in b) >= 4]
    if not blocks:
        return
    # A series comes first: "Handkommentar …, herausgegeben von …" – the title
    # is the block right before the author.
    author_at = next((i for i, role in persons if role == 'authors'), None)
    block = blocks[0]
    if author_at is not None and len(blocks) > 1 and author_at > body.index(blocks[1][-1]):
        block = [b for b in blocks if body.index(b[-1]) < author_at][-1]
        if max(line.height for line in block) < 0.4 * max(line.height for b in blocks for line in b):
            block = blocks[0]
    if len(block) > 1 and _SERIES.search(block[0].plain) and block[0].plain.split()[-1] not in _CONNECTING \
            and block[1].plain.split()[0] not in _CONNECTING:
        block = block[1:]

    main, rest = _split_title(block)
    texts = [line.text for line in main]
    for i, following in enumerate(main[1:]):      # "Geschichte. / des / …"
        if following.plain.split()[:1] and following.plain.split()[0] in _CONNECTING:
            texts[i] = texts[i].rstrip('.')
        elif main[i].comma and not following.text.startswith('('):             # "Gas-, Wasser-, Dampfleitungen, / Abwässeranlagen"
            texts[i] += ','
    title = _tidy(_join(texts))
    if author_at is not None:      # "… Erfindungen von / Samuel Thomson"
        title = re.sub(r'(?i)\s(?:von|by|par)$', '', title)
    title = _drop_stop(_normal_case(title, title=True))
    if title[:1].islower():
        title = title[0].upper() + title[1:]
    put('title', title[:250], main)
    if rest:
        put('subtitle', _drop_stop(_normal_case(_tidy(_join([line.text for line in rest])), title=True))[:400], rest)


def _split_title(block: list[_Line]) -> tuple[list[_Line], list[_Line]]:
    """Main title and the rest: the title goes on while the sentence does."""
    biggest = max(range(len(block)), key=lambda i: block[i].height * min(1, block[i].letters / 4)
                  * (1 if block[i].confidence >= 60 else 0.3))
    # Remains of stamps above the title
    first = 0
    while first < biggest and block[first].confidence < 60 and block[first].letters < 8:
        first += 1
    end = biggest
    for i in range(first, len(block) - 1):
        line, following = block[i], block[i + 1]
        last_word = line.plain.split()[-1] if line.plain.split() else ''
        first_word = following.plain.split()[0] if following.plain.split() else ''
        if i < biggest and not (_SUBTITLE.match(following.plain) and line.height > 0.8 * block[biggest].height):
            continue
        goes_on = last_word in _CONNECTING or line.text.endswith('-') or (
            first_word in _CONNECTING and not _SUBTITLE.match(following.plain)) or (
            following.height >= 0.8 * line.height and not _SUBTITLE.match(following.plain)
            and not line.text.endswith(('.', ';')))
        length = sum(len(entry.text) + 1 for entry in block[first:i + 2])
        end = i
        if not goes_on or length > 170:
            break
        end = i + 1
    return block[first:end + 1], block[end + 1:]


# --- Comparison with library catalogues ----------------------------------------

def surname_of(name: str) -> str:
    """'Joh. Fried. Blumenbach' -> 'Blumenbach'."""
    words = re.findall(r'[^\W\d_]{3,}(?:-[^\W\d_]+)*', name.split(',')[0])
    return words[-1] if words else ''


def _alike(a: str, b: str) -> float:
    """How far two texts are the same, whatever their spelling (0…1)."""
    keys = [' '.join(fold(w) for w in re.findall(r'\w+', clean_text(text))) for text in (a, b)]
    return SequenceMatcher(None, *keys, autojunk=False).ratio() if all(keys) else 0.0


def _same_surname(a: str, b: str) -> float:
    """'Hammer' and 'Hammer-Purgstall' are the same person."""
    return max(_alike(x, y) for x in {*name_forms(a), *a.split('-')} for y in {*name_forms(b), *b.split('-')} if len(x) > 2 and len(y) > 2) \
        if len(a) > 2 and len(b) > 2 else 0.0


def _same_work(facts: dict, page_text: str, record: dict) -> str:
    """'sure', 'likely' (the author is only mentioned on the page) or ''."""
    title = facts['title']['value'] if 'title' in facts else ''
    record_title = str(record.get('title') or '')
    names = [surname_of(name) for key in ('authors', 'editor') for name in str(record.get(key) or '').split(', ')]
    names = [n for n in names if n]
    if not title or not names:
        return ''
    likeness = max(_alike(title, record_title), _alike(title, _main_title(record)), similarity(title, record_title))
    known = [surname_of(facts[key]['value']) for key in ('authors', 'editor') if key in facts]
    if any(_same_surname(name, other) >= 0.8 for name in names for other in known):
        return 'sure' if likeness >= 0.7 else ''
    # "Goethes Gedichte": the author is named somewhere else on the page.
    on_page = any(fold(word).startswith(fold(name)) for name in names if len(name) >= 5
                  for word in re.findall(r'[^\W\d_]{5,}', page_text))
    return 'likely' if on_page and likeness >= 0.8 else ''


def _main_title(record: dict) -> str:
    """The title without its author, subtitle and volume."""
    title = re.split(r'\s+/\s+|\. (?=[A-ZÄÖÜ])| : | ; ', str(record.get('title') or ''))[0]
    return _without_names(title, record)


def _without_names(title: str, record: dict) -> str:
    names = [re.escape(surname_of(n)) for n in str(record.get('authors') or '').split(', ') if surname_of(n)]
    title = re.split(r'(?i)\s(?:von|durch|by|par)\s(?=(?:\S+\s){0,4}?(?:' + '|'.join(names or ['$^']) + r'))', title)[0]
    title = re.sub(r'(?i)[\s,.;]+(?:' + _NUMBER + r')\s+(?:band|t[h]?eil)\W*$', '', title)
    title = re.sub(r'\s*[(\[]\d{4}[)\]]\s*$', '', title)
    return title.strip(' =/:;,.-–')


def compare(facts: dict, page_text: str, records: list[dict], oldest: list[dict]) -> dict:
    """Correct and complete the facts read on the page with catalogue records
    of the same work. What stands on the page wins; the catalogue corrects
    misread letters and adds what the page does not say.

    Returns the facts with ``source`` ("page" or "catalogue") and, for
    corrected values, ``read`` (what was recognised).
    """
    result = {key: {**fact, 'source': 'page'} for key, fact in facts.items()}
    judged = [(r, _same_work(facts, page_text, r)) for r in [*records, *oldest]]
    same = [r for r, verdict in judged if verdict == 'sure']
    sure = bool(same)
    same = same or [r for r, verdict in judged if verdict]
    if not same:
        return result

    def value(key: str) -> str:
        return facts[key]['value'] if key in facts else ''

    def use(key: str, new, corrected: bool = False) -> None:
        if new in (None, '') or str(new) == value(key):
            return
        if corrected and _OTHER_LETTERS.search(value(key)) and not _OTHER_LETTERS.search(str(new)):
            return          # only a transcription of what the page says
        entry = {'value': str(new), 'lines': facts.get(key, {}).get('lines', []), 'source': 'catalogue'}
        if corrected:
            entry['read'] = value(key)
        result[key] = entry

    # Title: the record spelled most like the page.
    if sure:
        candidates = [text for r in same for text in (_main_title(r), _without_names(str(r['title']), r)) if text]
        best = max(candidates, key=lambda text: _alike(text, value('title')), default='')
        if _alike(best, value('title')) < 0.8:
            # Part of the title was not recognised as such, but is on the page.
            words = {fold(w) for w in re.findall(r'\w{4,}', clean_text(page_text))}

            def on_page(text):
                wanted = [fold(w) for w in re.findall(r'\w{4,}', text)]
                found = sum(w in words or bool(get_close_matches(w, words, 1, 0.8)) for w in wanted)
                return len(wanted) > 1 and found >= 0.8 * len(wanted)
            best = max((text for text in candidates if len(text) <= 200 and on_page(text)), key=len, default='')
        if best and _alike(best, value('title')) < 1:
            use('title', best[:250], corrected=True)

    # Author: the full name instead of "B. Langenbeck", spelled as on the page.
    year = value('year')
    read = value('authors')
    page_words = {fold(w) for w in re.findall(r'[^\W\d_]{3,}', clean_text(page_text))}
    names = []
    for r in same:
        for name in str(r.get('authors') or '').split(', '):
            surname = surname_of(name)
            if read:
                fits = _same_surname(surname, surname_of(read)) >= 0.75 and fold(name)[:1] == fold(read)[:1]
            else:     # not the editor, and not someone of another edition
                fits = _same_surname(surname, surname_of(value('editor'))) < 0.75 and (
                    any(w.startswith(fold(surname)) for w in page_words) or bool(year) and str(r.get('year')) == year)
            if surname and fits and _plain(surname) not in _CITY:
                names.append(name)
    if names:
        reference = surname_of(read)
        use('authors', max(set(names), key=lambda n: (
            round(_same_surname(surname_of(n), reference), 1) if read else 0, names.count(n), len(n))), corrected=bool(read))
    if not sure:
        return result

    # The very edition: same year.
    edition = [r for r in same if year and str(r.get('year') or '') == year]
    for key in ('place', 'publisher', 'edition'):
        found = [str(r[key]) for r in edition if r.get(key) and 'nicht ermittel' not in str(r[key])]
        if key == 'publisher':
            found = [name for name in map(_publisher_name, found) if name]
        if found and not value(key):
            use(key, max(set(found), key=found.count))
        elif found and key == 'publisher':
            close = max(found, key=lambda name: _alike(name, value(key)))
            if 0.9 <= _alike(close, value(key)) < 1:
                use(key, close, corrected=True)
    if 'volume' not in facts:
        # Reprints often carry the year of the original: no ISBN before 1965.
        for key in ('pages', 'categories', 'description', *(('isbn',) if year and int(year) >= 1965 else ())):
            use(key, next((r[key] for r in edition if r.get(key)), None))
    use('language', next((r['language'] for r in same if r.get('language')), None))

    # First published: the oldest edition any catalogue knows. A later edition
    # whose first edition no catalogue has gets no suggestion.
    title = result['title']['value']
    years = sorted(int(r['year']) for r in same if _alike(_main_title(r), title) >= 0.8 and str(r.get('year') or '').isdigit()
                   and int(r['year']) >= max(1450, int(r.get('author_born') or 0) + 14))
    if len(years) > 2 and years[1] - years[0] > 50:
        years.pop(0)        # one record far off the others: a typing error
    # Without a year on the page a late one is probably that of a reprint.
    if years and years[0] <= int(year or 1950):
        first = years[0]
        later = _EDITION.search(_plain(value('edition'))) and not re.match(r'erste|first|1\.', _plain(value('edition')))
        if not (later and str(first) == year):
            use('first_year', first)
    return result


# --- Fields of a collection ----------------------------------------------------

# Attributes shown for a title page, in this order.
SHOWN = ('title', 'subtitle', 'authors', 'editor', 'publisher', 'place', 'year', 'first_year', 'edition',
         'volume', 'pages', 'language', 'isbn', 'categories', 'description')
# Labels of fields that nobody mapped to an attribute, in simplified spelling.
_LABELS = {
    'title': 'titel buchtitel title name', 'subtitle': 'untertitel subtitle',
    'authors': 'autor autoren autorin verfasser verfasserin author authors',
    'editor': 'herausgeber herausgeberin hrsg editor', 'publisher': 'verlag verleger publisher',
    'place': 'erscheinungsort verlagsort druckort publikationsort', 'year': 'erscheinungsjahr jahr druckjahr year',
    'first_year': 'ersterscheinungsjahr ersterscheinung erstausgabe erstauflage', 'edition': 'auflage ausgabe edition',
    'volume': 'band bandnummer volume', 'pages': 'seitenzahl seiten pages', 'language': 'sprache language',
}
# What a click on "create fields" adds when the collection has no such field.
CREATABLE = ('authors', 'editor', 'publisher', 'place', 'year', 'first_year', 'edition', 'volume')
_FILLABLE = ('text', 'textarea', 'number', 'year', 'isbn', 'barcode')


def fields_for(definitions) -> dict:
    """``{attribute: field}``: by the field's mapping, otherwise by its label."""
    from .rendering import LOCATION_KEYS     # "Ort" is where the item is kept
    usable = [fd for fd in definitions if fd.field_type in _FILLABLE]
    result: dict = {}
    for fd in usable:
        attribute = (fd.config or {}).get('lookup_attribute')
        if attribute in SHOWN:
            result.setdefault(attribute, fd)
    for fd in usable:
        if (fd.config or {}).get('lookup_attribute') or fd.key in LOCATION_KEYS:
            continue
        words = re.findall(r'[a-z]+', _plain(re.sub(r'\(.*?\)', '', str(fd.label))))
        for attribute, labels in _LABELS.items():
            if attribute not in result and any(word in labels.split() for word in words):
                result[attribute] = fd
                break
    return result
