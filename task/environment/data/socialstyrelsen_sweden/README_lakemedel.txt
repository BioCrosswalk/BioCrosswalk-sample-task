Läkemedel
=========


Översikt
========

Filen innehåller uppgifter om läkemedel som hämtats ut mot recept på apotek. Receptfria 
läkemedel eller rekvirerade läkemedel till sluten och öppen vård ingår inte.

Läs mer om vad du ska tänka på när du tolkar statistiken här: 
http://www.socialstyrelsen.se/statistik/statistikdatabas/hjalp/lakemedel

-------
ATC-kod
Läkemedel delas in i grupper efter det så kallade ATC-systemet (the Anatomical Therapeutic Chemical 
classification system). ATC-systemet består av 14 huvudgrupper. Varje huvudgrupp delas sedan in i 
undergrupper i flera nivåer. Indelningen baseras på vilket organ eller system i kroppen som läkemedlet 
verkar på och på dess terapeutiska, farmakologiska och kemiska egenskaper. Läkemedlet delas in baserat 
på det huvudsakliga användningsområdet (fastställt av WHO) även om det kan användas för flera olika 
ändamål (i undantagsfall kan en substans dock ha flera ATC-koder). Den mest detaljerade nivån består av 
en sjuställig kod och motsvarar läkemedlets versamma/aktiva substans (till exempel N02BE01 Paracetamol). 
Du kan själv söka efter ATC-koder på FASS:s hemsida: http://www.fass.se/LIF/atcregister.

Namnen på ATC-grupperna kan ibland vara otydliga eller missvisande. Alla läkemedel vid hjärtsjukdomar 
finns exempelvis inte under C01 Medel vid hjärtsjukdomar och N05A Neuroleptika (neuroleptika är 
läkemedel som används vid behandling av psykoser) innehåller läkemedel med utbredd användning på andra 
indikationer än psykos. Ett alternativ kan vara att använda läkemedelsgrupperna som är utvalda och 
definierade av sakkunniga på Socialstyrelsen.

I statistikdatabasen används alltid den senaste tillgängliga versionen av ATC-systemet, för alla tillgängliga 
år. Till exempel, om det sista tillgängliga året i databasen är 2017 så används 2018 års ATC-version för åren 
2006–2017.

Läs mer om ATC-systemet här: https://www.whocc.no/atc/structure_and_principles/.

-------
Regioner
Uppgiften bygger på patientens folkbokföringsort vid receptuttaget.

-------
Ålder
Ålder beräknas som expeditionsår (året då läkemedlet hämtades ut) minus patientens födelseår.

-------
Mått
* Antal patienter: Antal personer som minst en gång under året hämtat ut ett läkemedel. Det är inte 
likställt med antal patienter som kontinuerligt använder läkemedlet. Det går oftast inte att summera 
antal patienter i olika ATC-koder eller läkemedelsgrupper eftersom samma person kan ha hämtat ut flera 
olika läkemedel under ett år och därmed skulle dubbelräknas.

* Patienter/1000 invånare: Antal patienter, dividerat med den totala befolkningen i aktuell grupp 
(åldersgrupp, län etc.) och sedan multiplicerat med 1000. Används för att jämföra läkemedelsanvändningen 
mellan olika grupper eller år, för att ta hänsyn till skillnader i befolkningsstorleken. Befolkningen 
den 1 januari det aktuella året har använts i beräkningarna.

* Antal expedieringar: Antal expedieringar i läkemedelsstatistiken motsvarar antal uttag av en förskriven 
läkemedelsvara. En läkemedelsvara är ett namngivet läkemedel med en viss styrka, läkemedelsform, 
förpackningsstorlek och förpackningstyp (till exempel Trombyl, tablett, 75 mg, 100 stycken). Om två 
förpackningar av samma läkemedel men av olika storlek hämtats ut kommer det alltså att räknas som två expedieringar.

Dosexpedierade läkemedel genererar oftast fler expedieringar än vanlig expediering (hela förpackningar) eftersom 
en mindre mängd läkemedel hämtas ut vid varje tillfälle. Dosexpediering innebär att läkemedel tas ut ur sin 
originalförpackning och läggs i dospåsar, så att alla läkemedel som en person ska inta vid samma tillfälle ligger 
i samma dospåse. Patienter med dosexpedierade läkemedel hämtar normalt ut läkemedel för två veckors bruk åt gången.

Notera: Måttet antal expedieringar motsvarar det som tidigare kallades antal recept i statistikdatabasen. 
Den benämningen var dock missvisande eftersom flera expedieringar kan göras på samma recept.

* Expedieringar/1000 invånare: Antal expedieringar, dividerat med den totala befolkningen i aktuell grupp 
(åldersgrupp, län etc.) och sedan multiplicerat med 1000. Används för att jämföra läkemedelsanvändningen 
mellan olika grupper eller år, för att ta hänsyn till skillnader i befolkningsstorleken. Befolkningen 
den 1 januari det aktuella året har använts i beräkningarna.

* Befolkning: Befolkningen den 1 januari det aktuella året.

Filinformation
==============

ZIP filen innehåller följande CSV-filer:

CSV-filer med data som innehåller fälten koder + värde:
Läkemedel - data - antal patienter - *.csv
Läkemedel - data - antal expedieringar - *.csv
Läkemedel - data - befolkning - *.csv
Läkemedel - data - patienter per 1000 invånare - *.csv
Läkemedel - data - expedieringar per 1000 invånare - *.csv

CSV-filer med meta som innehåller fälten kod + text:
Läkemedel - meta - ATC.csv
Läkemedel - meta - kön.csv
Läkemedel - meta - mått.csv
Läkemedel - meta - regioner.csv
Läkemedel - meta - åldrar.csv

CSV-filerna är semikolonseparerade med teckenkodning UTF-8.
Första raden i CSV-filerna innehåller en rubrikrad.

Kopplingen mellan CSV-filerna görs med hjälp av fälten med koder.
Till exempel är koderna i fältet Kön samma i CSV-filen "Läkemedel - data - antal patienter - *.csv"
som i CSV-filen "Läkemedel - meta - kön.csv".
Så för att koppla texten för kön till filen med data så kopplas de ihop med hjälp av fältet Kön i båda filerna.


Detaljerad filinformation
=========================

Filerna "Läkemedel - data - antal patienter - *.csv", "Läkemedel - data - antal expedieringar - *.csv" och "Läkemedel - data - befolkning - *.csv".
Innehåller fälten "Mått;År;Region;ATC­kod;Kön;Ålder;Värde".
Mått, innehåller heltal, 1 tecken.
År, innehåller årtal, 4 tecken.
Region, innehåller heltal, max 2 tecken.
ATC­kod, innehåller text, max 7 tecken
Kön, innehåller heltal, 1 tecken.
Ålder, innehåller heltal, max 2 tecken.
Värde, innehåller heltal.

Filerna "Läkemedel - data - patienter per 1000 invånare - *.csv" och "Läkemedel - data - expedieringar per 1000 invånare - *.csv".
Innehåller fälten "Mått;År;Region;ATC­kod;Kön;Ålder;Värde".
Mått, innehåller heltal, 1 tecken.
År, innehåller årtal, 4 tecken.
Region, innehåller heltal, max 2 tecken.
ATC­kod, innehåller text, max 7 tecken
Kön, innehåller heltal, 1 tecken.
Ålder, innehåller heltal, max 2 tecken.
Värde, innehåller decimaltal.

Även rader som saknar ett värde finns med. Fältet Värde är då tomt.
Till exempel en rad med värde: "2;2014;0;A01AA01;1;18;50,66"
Och samma rad fast utan värde: "2;2014;0;A01AA01;1;18;"

Filen "Läkemedel - meta - ATC.csv"
Innehåller fälten "ATC;Text"
ATC, innehåller text, max 7 tecken
Text, innehåller text, max 101 tecken

Filen "Läkemedel - meta - kön.csv"
Innehåller fälten "Kön;Text"
Kön, innehåller heltal, 1 tecken.
Text, innehåller text, max 10 tecken.

Filen "Läkemedel - meta - mått.csv"
Innehåller fälten "Mått;Text"
Mått, innehåller heltal, 1 tecken.
Text, innehåller text, max 25 tecken.

Filen "Läkemedel - meta - regioner.csv"
Innehåller fälten "Region;Text"
Region, innehåller heltal, max 2 tecken.
Text, innehåller text, max 20 tecken.

Filen "Läkemedel - meta - åldrar.csv"
Innehåller fälten "Ålder;Text"
Ålder, innehåller heltal, max 2 tecken.
Text, innehåller text, max 6 tecken.


Vid användning av uppgifterna
=============================

Ange källa:
Läkemedel [Socialstyrelsens statistikdatabas]. Stockholm: Socialstyrelsen. [citerad: datum och klockslag]. 
Tillgänglig från: Länk till ”För utvecklare”
