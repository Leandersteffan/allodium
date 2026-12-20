# Allodium

*A briefing on the ground.*

Allodium is an old word for land held in your own right, free of a lord. This site gives you a briefing on the ground you click: who holds it, what it is, and what the public record says about it.

## Why

You can see a satellite photo of almost anywhere and still not know who holds the ground, how cold the winter is, or whether a road is really there. Those answers live in separate public files, and the files do not publish the same things. Some name an owner. Some name a parcel and withhold the owner's name. Some publish nothing you can query.

Allodium queries the files that will answer for that exact point, and it repeats what they return. If a file does not answer, the page says so.

The project started from a different idea: scan the world for hidden cabins. That would have produced a map of other people's private places, and it was the wrong thing to build. The useful question was about the ground itself. Click a lot, a ridge, or a reserve, and read the public record.

## What you can do

- Click anywhere on the zoomable world map.
- Search an address. This only moves the map. There is no search by a person's name.
- Read the ten sections for the point you clicked.
- See the parcel's outline on the map, in red, when the file draws one. It is dashed when the file only had a nearby parcel, and the map zooms out when the parcel is larger than the view.
- Compare a town lot with a forest, or see which governments name an owner and which ones leave the name out.
- Check a point before you trust a listing, a video, or a pin someone else dropped.

Allodium does not tell you that you can buy the land, build on it, or take the water.

## What a click returns

Ten sections. Each names its source. If a service does not answer, that section says so, and the rest still arrives.

- Who holds it: the owner, the owner type, or the parcel, depending on what the public file carries, and the values on the roll when the file has them.
- What kind of land it is: the United States public-land inventory, with the manager and the protection class.
- Indigenous land: whether a tribal or legislative inventory names the ground.
- Ground cover: what one 10 m satellite pixel from 2023 shows.
- Flood: the FEMA zone, from a copy made about October 2022 (United States only).
- Soil: clay, sand, silt, and pH in the top 5 cm, from a soil model.
- Winter: January temperatures from 2015 through 2024 and the frost-free season, on a weather grid of about ten kilometers.
- Water: the nearest mapped waterway and spring.
- Power: the nearest mapped power line.
- Getting there: the nearest mapped road, plus the elevation and the slope.

## The owner page

When the owner of record is a company, a nonprofit, a trust that names no person, or a government, "Who holds it" links to an owner page. It replaces the sidebar, and its address (`/?lat=…&lon=…&owner`) can be reloaded and shared. The page takes the point you clicked, not a name: the server asks the parcel files at that point again and uses the owner it finds there. A person or a family trust gets no page.

- Land it holds in this file: the other parcels under the same name in the file that answered the click, with parcel number, acres, roll value and purchase date, and their outlines on the map. A row or an outline opens that lot's own brief. Spellings that differ only by a company form or a note in parentheses are listed apart and not added to the totals. Other organisations in the file that share its mailing address are named; the address itself is never shown, and a registered agent's office links nothing. Other organisations whose names start with the same unusual word (YP EIGHT LLC and YP PTARMIGAN LLC) are named too, as a guess by name only; a word that many names in the file start with links nothing. The land of both groups is listed apart, drawn dashed, and never added to the totals.
- Registration: the open registries of New York, Colorado, Oregon, Connecticut, Texas and Pennsylvania, then GLEIF, then Wikidata through the LEI. Officers appear as the registry lists them, title and name.
- Who is behind it: GLEIF parents or GLEIF's stated reason for none, UCC filings in Colorado, Connecticut and Oregon, other organisations at the same registry address, an exact name in the ICIJ Offshore Leaks, and the organisations that file with the SEC from its tax-bill address (many filers there usually mean an accountant or manager that takes mail for clients). When none of these answer, the page says why owners are not public.
- Money: the latest 990 for a nonprofit (via ProPublica), federal money from USAspending, and the roll value of the land listed.
- What it does: EPA facilities and penalties, federal lobbying, and federal political donations by the organisation or a committee named after it (FEC; people who give are never listed). Court cases that name it come from CourtListener when the site has a token; they are always possible matches. For a government, FEMA public assistance.

A match counts only when the names are equal after punctuation, THE, and spellings such as L.L.C. and LLC are set aside, and the source's state agrees with the roll's mailing state. A match on the name alone goes under "Possible matches". Each source has its own timeout, a one-day cache and a rate limit, and says "This source is busy" when its quota is used up.

All SEC lookups (annual reports, subsidiaries, Form D, and the other filers at the tax-bill address) need your email address, because the SEC turns away automated tools that send no contact. Without it they stay off and the page says so; see "Your settings" under "Run it". `ALLODIUM_FEC_KEY` (a free api.data.gov key; without it the shared `DEMO_KEY`, a few searches an hour) and `ALLODIUM_COURTLISTENER_TOKEN` (a free CourtListener account) are optional. A person or a family trust gets a page too, with only the land they hold in the file that answered; `ALLODIUM_PERSON_PAGES=0` turns those pages off.

## Where the holder is connected

Montana, North Carolina, New York, Connecticut, Massachusetts, Wisconsin, Vermont, Florida, Ohio, Arkansas, Texas, Tennessee, West Virginia, and Mississippi name an owner statewide when the file has one. Wisconsin says so when a county withholds the name. Vermont says so when a parcel is not matched to the town grand list. The Tennessee state file leaves out nine counties, among them Davidson, Shelby, Knox, and Hamilton. Minnesota names an owner only in the 60 of 87 counties that publish open parcel data, and a click elsewhere in the state finds no parcel. West Virginia names the owner and carries no values. The Mississippi file is the August 2024 compilation of county files by MARIS and MDEQ, in a west and an east layer. It is a snapshot, not the live roll, and some counties are thin or missing.

Ohio, Utah, Texas, and Mississippi compile county files, and a county file can be years old. The page shows the date or the tax year when the file gives one.

Where a state has no statewide owner file, some county and city files name the owner: Maricopa County in Arizona; Detroit and Macomb County in Michigan; Philadelphia and Montgomery County in Pennsylvania; Lake County in Illinois; St. Louis County and the City of St. Louis in Missouri; Oklahoma, Tulsa, and Canadian counties in Oklahoma; Sioux Falls and Pennington County in South Dakota; Scott County in Iowa; Atlanta, DeKalb County, and Gwinnett County in Georgia; Bernalillo County, Doña Ana County, and the City of Santa Fe in New Mexico; and Washoe County in Nevada. In four states whose statewide file names only a parcel, a county file adds the owner: Laramie County in Wyoming, Marion County (Indianapolis) in Indiana, Cass County in North Dakota, and Prince William County in Virginia. The page keeps each file's word for the person it names. Detroit and Lake County name the taxpayer, Scott County the deed holder, and Pennington County the grantee on the last recorded deed. Atlanta, Bernalillo County, Santa Fe, and Tulsa County are read from a city or regional copy of the assessor's file, so the assessor's own record can be newer.

Washington's public statewide file leaves the owner name out. The state's parcel project collects the counties' names, and its public copy removes them. Eighteen county files put a name back: Snohomish, Spokane, Clark, Thurston, Yakima, Whatcom, Benton, Skagit, Grant, Island, Chelan, Clallam, Mason, Walla Walla, Kittitas, Pend Oreille, Skamania, and Lincoln. Together they hold about 46% of the state's people (2020 census). Most of them also carry values. Spokane, Clark, and Chelan are read from a city copy of the county file: Spokane's is a City of Spokane service the city names as a test, Clark's is the City of Battle Ground copy in two layers (inside and outside the city), and Chelan's is the City of Wenatchee copy. Island names the taxpayer. Grant was last updated in October 2023, Mason in January 2024, and Kittitas is a 2022 water-bank layer, not the live roll. Clallam does not date its records, and the Lincoln service does not say who publishes it.

King, Pierce, and Kitsap counties, about 45% of Washington, publish no owner name in a free public service. King publishes two partial layers, and both are joined to its parcel file by parcel number. Its publicly owned lands name the taxpayer where that taxpayer is a public body, such as the City of Seattle. Its sales of the last three years name the buyer, about one parcel in six. A buyer is shown as the buyer in that sale, with its date and price, not as the taxpayer, since the land may have been sold again. Every King click also gets the appraised values and the assessor's page, which names the current taxpayer. Everywhere in Washington, the statewide file links the county's own page for the parcel. Where that page was seen to name someone, at a government parcel, the link says so: the owner of record in Island, Jefferson, San Juan, Skagit, Thurston, Wahkiakum, Walla Walla, and Whatcom, and the taxpayer in King and Kitsap (and in Klickitat, on the treasurer's page). Elsewhere the link only says it is the county assessor's page. Some of those pages refused or timed out from here, some ask you to accept terms first, and some draw the record with a script.

California's public statewide file leaves the owner name out as well, and most counties keep names out of their free services, among them Orange, Santa Clara, Alameda, and Sacramento, whose assessors say they keep names off the web. Seven county files name the owner: Los Angeles, San Diego, San Bernardino, El Dorado, Mendocino, Mariposa, and Contra Costa, about 43% of the state's people, and the City of Oakland names owners inside Oakland. Contra Costa's countywide layer is kept by the City of San Ramon for its mailing app and carries no date. Riverside County's parcel server holds owner names but sits behind a bot check, so it is not connected. Los Angeles names come from the assessor parcel layer in a county Regional Planning service, which covers the whole county with the 2026 roll. The LA County Assessor itself says it does not show owner names on its website, so the app says the name is the planning department's copy of the roll. San Diego's is the assessor parcel layer in the county's planning service. San Bernardino's is a county layer kept for its permit system, so it can change without notice. El Dorado's is a November 2022 snapshot. Copies of other counties' rolls made by consultants, fire-safe councils, and land trusts (Riverside, Sonoma, Solano, Placer, and Butte among them) are left out, because their age and licence are unclear, and the Solano copy is licensed data. A Yolo County layer with owner names is left out too. It is named as internal, and the county's public parcel layers leave the names out.

A county or city file is asked before the statewide file that shares its ground. Each county is searched with a rectangle around it, and a rectangle is not a border. If the county file has no parcel at the point, the click falls through to the statewide file.

Some servers answer a small box but not a point. When a point query comes back empty, the page asks again with a box about 100 m across. It takes the parcel that holds the point. If none does, it shows the nearest parcel, says that it is the nearest, and gives the distance. A parcel that holds the point, from any connected file, beats a nearest parcel.

Maryland's state parcel file has no owner name. The page shows the appraised values and links the SDAT record for the account. That record is the state's own page, and it is where the owner is shown.

In Alaska, Anchorage names the owner. Archived extracts name the owner for Fairbanks North Star, Juneau, and Skagway.

The statewide files for California, Idaho, Washington, Wyoming, Virginia, Indiana, Maine, New Hampshire, Delaware, Hawaii, and Pennsylvania, and the Sitka archive, identify a parcel and leave the name out. In California and Washington a county file adds the name where one is connected. The Maine file covers the organized towns, and some towns' parcels are years old. The unorganized territory is in a separate Maine Revenue Services file that is not connected. The Pennsylvania clearinghouse (PASDA) mosaic covers the 40 of 67 counties that send it parcels. Armstrong, Beaver, Cameron, Carbon, Clarion, Clearfield, Clinton, Delaware, Elk, Greene, Huntingdon, Jefferson, Lackawanna, Lawrence, Lebanon, Luzerne, McKean, Northampton, Northumberland, Potter, Schuylkill, Somerset, Sullivan, Susquehanna, Tioga, Wayne, and Westmoreland are not in it. The County of Hawaii file adds land and building values and names a major landholder, such as Govt. State or Kamehameha Schools, when one holds the parcel, and says other for the rest. That class is not the owner of record.

The New Jersey file has an owner field, but it was blank at every point tested, including the State House. The blanks are likely from Daniel's Law, which lets covered people have their names withheld from public records. The page says the name is blank and shows the values. The North Slope archive gives an owner type, such as Federal, and does not name a person.

Utah gives an owner type, such as Private or State, and no name. The type is not from the county roll. UGRC fills it from the statewide land-ownership map at the center of each parcel, and that map tracks federal, state trust, and tribal land and counts city, county, and other government land outside the public-lands inventory as private. So the State Capitol parcel is marked Private. North Dakota gives a parcel and, where a county fills it, an ownership class.

British Columbia gives an owner type: Crown, private, or unclassified. The search covers a box larger than the province, including a strip of Alberta and part of the Alaska panhandle, so a click there can miss. Saskatchewan gives a parcel id and a legal land description, and does not name the owner. New Brunswick and Prince Edward Island give a PID and do not name the owner. The New Brunswick search box also covers part of Maine and Quebec, so a click there can miss.

Nova Scotia's parcel map, the Nova Scotia Property Records Database (NSPRD), is not used. The province publishes it under a restricted map-service licence and sells the data, and nothing in that licence lets a free public site query it and show its PIDs. The open Nova Scotia Crown land file is used instead. It says whether a point is provincial Crown land, held in full or in part by the Department of Natural Resources and Renewables. It names no PID and no private owner, so a click elsewhere in the province says the open data names no parcel.

Ontario, Quebec, and the Prairie provinces have no free owner data. Ontario's parcel fabric is commercial. Quebec's open cadastre gives a lot number and keeps the owner in the paid land register, and its service did not answer from the connection used to build this version. Alberta's provincial parcels are paid. Winnipeg, Calgary, and Edmonton publish assessments without owner names, and those city files are not connected.

The statewide Alaska file now requires a token, so it is not used. Colorado and Nebraska publish statewide parcel services, but both timed out from the connection used to build this version, so neither is connected. Oregon's statewide tax lots are a display map that does not answer a query. Some county files that name owners are left out because of their terms or their age: Bucks County in Pennsylvania says not for commercial use or resale, Linn County in Iowa forbids reproducing its data, DuPage County in Illinois is complete only to 2016, and the free Las Vegas copy of the Clark County roll in Nevada carries data the county sells. The other states are absent because no free statewide service answered a point.

## What this version does not claim

- A stream is not drinking water and not a water right. No water sample is attached to the click, so no water quality is shown.
- A national forest is not a vacant lot.
- A missing road is not proof that you cannot get there.
- The weather grid is about ten kilometers, so a valley and the ridge above it can share one number.
- Owner mailing addresses are not shown.
- A value on the roll is the assessor's figure, not a sale price. Each value keeps the name the file gives it, such as just value, assessed value, or market value, and those are not the same thing.
- A 10 m pixel does not say what you may build there.
- The flood copy is from about October 2022 and leaves out much of ordinary zone X and open water. An empty result is not a promise of dry ground.
- A soil model is not a hole dug on the spot.
- An indigenous-land polygon is an inventory, not a title. An empty result does not mean the land has no indigenous interest.
- Quebec's open cadastre gives a lot number, not an owner. Its service did not answer from here, so it is not used.
- An archived Alaska extract is not the live roll.
- A Saskatchewan parcel number is not a title, and neither is a PID from New Brunswick or Prince Edward Island.
- A miss in the Nova Scotia Crown land file is not proof of private land. Federal land and land held by other provincial departments are not in that file.
- An owner type is not an owner. The Utah type comes from a land-ownership map, not the county roll, and it counts city, county, and other government land outside the public-lands inventory as private.
- A statewide file is a set of county files. Some counties are missing, and some are years old.
- A tax roll can lag a sale. It shows who was assessed, not the result of a title search. A taxpayer, a deed holder, or the grantee on the last deed is not always the owner today.
- A nearest parcel is not the parcel at the point. The page says when it shows one and how far away it is.
- A county search box is a rectangle, not the county line. A click just outside a county can fall in its box, and then the statewide file answers or nothing does.
- A blank New Jersey owner is likely a Daniel's Law redaction. It is not proof that the parcel has no owner.
- The Mississippi file is a 2024 snapshot with gaps. The Hawaii County major-landholder class is not the owner of record.
- A King County parcel without a name is not public land and has not sold in the last three years. It does not mean the owner was withheld for that parcel alone.
- A link to a Washington county page is not an owner. The page can change, and some pages show the taxpayer, not the owner.

## Run it

Windows:

```
py -3 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8766
```

macOS and Linux:

```
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8766
```

Then open http://127.0.0.1:8766. Port 8765 is often already taken, which is why this project uses 8766.

### Your settings

Copy `.env.example` to `.env` in the project folder. Git never uploads `.env`, so what you put there stays on your computer.

```
cp .env.example .env
```

**Needed for the SEC lookups:** put your own email address after `ALLODIUM_SEC_CONTACT=`, for example `ALLODIUM_SEC_CONTACT=you@example.org`. The SEC asks every automated tool for a contact and refuses the ones without it. If you leave it blank, the owner page makes no SEC lookups and says so. **Optional, for company registrations in every state:** `ALLODIUM_OPENCORPORATES_TOKEN=`. OpenCorporates gives free access to public-benefit projects on request: ask through the contact form on https://opencorporates.com/plug-in-our-data/ ("Get free at-scale access"). Its paid plans start at £2,250 a year; this project does not need one. With a key, the owner page shows where a company is registered, since when, its registered agent and its current managers and officers, for states whose own registry is only a search page, such as California and Montana. OpenCorporates' data is under the Open Database Licence: the page names it as the source, and anything you build from it has to be shared under the same licence.

Where a state only has a search page, the owner page's "Look it up in …" link copies the owner's name before it opens the page, so it only needs pasting into the search box.

The other settings in the file are optional. Restart the server after changing `.env`.

## Tests

The tests cover the owner page on recorded answers (the owner-kind check, the land list, each registry and money source, and the rule that the API takes a point and never a name), the check that decides whether an owner of record is a government holder, the order in which county and statewide files are asked, the fall-through from a county file to the statewide one, the choice of a parcel from a box answer, and the label on a Washington county page link. They do not touch the network. They need pytest, which is not in `requirements.txt` because the site does not use it:

```
.venv/bin/python -m pip install pytest
.venv/bin/python -m pytest
```

## License

The code is released under the MIT license. See `LICENSE`. The license does not cover the records, the imagery, or the map data that a click fetches. Those stay with their sources.

## Sources

- Name lists for reading a person's name (which word is the first name, and whether a trust is named after a person), US Census Bureau, public domain, built into app/data/names.tsv by scripts/build_names.py and never asked at run time: 1990 first names https://www2.census.gov/topics/genealogy/1990surnames/ and 2010 family names https://www2.census.gov/topics/genealogy/2010surnames/names.zip

- Montana cadastral parcels: https://gisservice.mt.gov/ArcGIS/rest/services/msdi_cadastral_map_v1/MapServer/1/query
- California statewide parcels: https://bz1uwWPKUInZBK94.svcs5.arcgis.com/bz1uwWPKUInZBK94/arcgis/rest/services/CA_Statewide_Parcels_Public_view/FeatureServer/0
- Idaho public parcels: https://services1.arcgis.com/CNPdEkvnGl65jCX8/arcgis/rest/services/Public_Idaho_Parcels_/FeatureServer/7
- Washington State parcels, public copy with the names removed, and a link to each county's parcel page: https://services.arcgis.com/jsIt88o09Q0r1j8h/arcgis/rest/services/Current_Parcels/FeatureServer/0
- Wyoming parcels: https://services3.arcgis.com/r0iJ85SKZ4zAzz3P/arcgis/rest/services/Wyoming_Parcels_for_2026/FeatureServer/0
- North Carolina parcels: https://services.nconemap.gov/secure/rest/services/NC1Map_Parcels/MapServer/1
- Virginia parcels: https://vginmaps.vdem.virginia.gov/arcgis/rest/services/VA_Base_Layers/VA_Parcels/FeatureServer/0
- Maryland parcel boundaries, values and a link to the SDAT record, no name: https://mdgeodata.md.gov/imap/rest/services/PlanningCadastre/MD_ParcelBoundaries/MapServer/0
- New York tax parcels: https://services6.arcgis.com/EbVsqZ18sv1kVJ3k/arcgis/rest/services/NYS_Tax_Parcels_Public/FeatureServer/1
- Connecticut parcels and CAMA: https://services3.arcgis.com/3FL1kr7L4LvwA2Kb/arcgis/rest/services/Connecticut_CAMA_and_Parcel_Layer/FeatureServer/0
- Massachusetts property tax parcels: https://services1.arcgis.com/hGdibHYSPO59RG1h/arcgis/rest/services/Massachusetts_Property_Tax_Parcels/FeatureServer/0
- Wisconsin statewide parcels: https://services3.arcgis.com/n6uYoouQZW75n5WI/arcgis/rest/services/Wisconsin_Statewide_Parcels_DB/FeatureServer/0
- Anchorage property information: https://services2.arcgis.com/Ce3DhLRthdwbHlfF/ArcGIS/rest/services/PropertyInformation_Hosted/FeatureServer/0
- Alaska DNR, Fairbanks North Star borough parcels, archive: https://arcgis.dnr.alaska.gov/arcgis/rest/services/OpenData/Administrative_BoroughParcels/FeatureServer/9
- Alaska DNR, Juneau parcels, archive: https://arcgis.dnr.alaska.gov/arcgis/rest/services/OpenData/Administrative_BoroughParcels/FeatureServer/3
- Alaska DNR, North Slope borough parcels, archive: https://arcgis.dnr.alaska.gov/arcgis/rest/services/OpenData/Administrative_BoroughParcels/FeatureServer/8
- Alaska DNR, Skagway parcels, archive: https://arcgis.dnr.alaska.gov/arcgis/rest/services/OpenData/Administrative_BoroughParcels/FeatureServer/11
- Alaska DNR, Sitka parcels, archive: https://arcgis.dnr.alaska.gov/arcgis/rest/services/OpenData/Administrative_BoroughParcels/FeatureServer/10
- ParcelMap BC, public parcel polygons: https://delivery.maps.gov.bc.ca/arcgis/rest/services/whse/bcgw_pub_whse_cadastre/MapServer/1
- Information Services Corporation surface parcels, via SaskGIS: https://geis.tsask.ca/arcgis/rest/services/GEIS/MapServer/3
- UGRC Utah statewide parcels, owner type and no name: https://services1.arcgis.com/99lidPhWCzftIe9K/arcgis/rest/services/UtahStatewideParcels/FeatureServer/0
- VCGI Vermont standardized parcels with the grand list, owner name: https://services1.arcgis.com/BkFxaEFNwHqX3tAw/arcgis/rest/services/FS_VCGI_OPENDATA_Cadastral_VTPARCELS_poly_standardized_parcels_SP_v1/FeatureServer/0
- NJGIN parcels with MOD-IV attributes, owner field blank where tested: https://maps.nj.gov/arcgis/rest/services/Framework/Cadastral/MapServer/0
- Florida Department of Revenue statewide cadastral, via the Florida Geographic Information Office, owner name: https://services9.arcgis.com/Gh9awoU677aKree0/arcgis/rest/services/Florida_Statewide_Cadastral/FeatureServer/0
- Ohio Department of Natural Resources statewide parcels, owner name: https://gis.ohiodnr.gov/arcgis/rest/services/OIT_Services/odnr_landbase/MapServer/4
- NDGISHub North Dakota statewide parcels, no name, sometimes an ownership class: https://services1.arcgis.com/GOcSXpzwBHyk2nog/arcgis/rest/services/NDGISHUB_Parcels/FeatureServer/0
- MnGeo Minnesota parcels from opt-in open data counties, owner name where a county publishes it: https://enterprise.gisdata.mn.gov/aghost/rest/services/us_mn_state_mngeo/plan_parcels_open/FeatureServer/0
- IndianaMap parcel boundaries, no name: https://gisdata.in.gov/server/rest/services/Hosted/Parcel_Boundaries_of_Indiana_Current/FeatureServer/0
- Tennessee property boundaries, public use, owner name in 86 of 95 counties: https://services1.arcgis.com/YuVBSS7Y1of2Qud1/arcgis/rest/services/Tennessee_Property_Boundaries_Public_Use/FeatureServer/0
- Arkansas GIS Office parcel polygons, owner name: https://gis.arkansas.gov/arcgis/rest/services/FEATURESERVICES/Planning_Cadastre/FeatureServer/6
- TxGIO StratMap land parcels, owner name, read with identify because the layer does not allow a query: https://feature.geographic.texas.gov/arcgis/rest/services/Parcels/stratmap_land_parcels_48_most_recent/MapServer/0
- GeoNB, Service New Brunswick parcels, PID and no name: https://geonb.snb.ca/arcgis/rest/services/GeoNB_SNB_Parcels/MapServer/0
- Nova Scotia Crown land, Open Government Licence - Nova Scotia, provincial Crown land only: https://data.novascotia.ca/resource/3nka-59nz.json
- West Virginia statewide parcels, WV GIS Technical Center, owner name: https://services.wvgis.wvu.edu/arcgis/rest/services/Planning_Cadastre/WV_Parcels/MapServer/0
- MARIS and MDEQ Mississippi parcels, August 2024, owner name, west layer: https://gis.mississippi.edu/server/rest/services/Cadastral/MS_Parcels_August_2024/MapServer/1
- MARIS and MDEQ Mississippi parcels, August 2024, owner name, east layer: https://gis.mississippi.edu/server/rest/services/Cadastral/MS_Parcels_August_2024/MapServer/2
- FirstMap Delaware state parcels, no name: https://enterprise.firstmap.delaware.gov/arcgis/rest/services/PlanningCadastre/DE_StateParcels/FeatureServer/0
- NH GRANIT parcel mosaic, no name: https://nhgeodata.unh.edu/nhgeodata/rest/services/CAD/ParcelMosaic/MapServer/1
- Maine GeoLibrary parcels, organized towns, no name: https://services1.arcgis.com/RbMX0mRVOFNTdLzd/ArcGIS/rest/services/Parcels/FeatureServer/38
- PASDA Pennsylvania parcels mosaic, 40 of 67 counties, no name: https://services.pasda.psu.edu/server/rest/services/PA_Parcels/MapServer/1
- Hawaii Statewide GIS Program, statewide tax map keys, no name: https://geodata.hawaii.gov/arcgis/rest/services/ParcelsZoning/MapServer/25
- County of Hawaii parcels, major-landholder class and values: https://geodata.hawaii.gov/arcgis/rest/services/ParcelsZoning/MapServer/5
- Maricopa County Assessor parcels, owner name: https://gis.mcassessor.maricopa.gov/arcgis/rest/services/Parcels/MapServer/0
- City of Detroit Assessor parcel file, taxpayer name: https://services2.arcgis.com/qvkbeam7Wirps6zC/arcgis/rest/services/parcel_file_current/FeatureServer/0
- Macomb County tax parcels, owner name: https://services6.arcgis.com/K0qS4r8AEJxrE8em/arcgis/rest/services/Macomb_County_Parcel_Data/FeatureServer/10
- City of Philadelphia Water Department parcels, owner name: https://services.arcgis.com/fLeGjb7u4uXqeF9q/arcgis/rest/services/PWD_PARCELS/FeatureServer/0
- Montgomery County, Pennsylvania, parcels, owner name: https://services1.arcgis.com/kOChldNuKsox8qZD/arcgis/rest/services/Montgomery_County_Parcels/FeatureServer/6
- Lake County, Illinois, parcel polygons, taxpayer name: https://services3.arcgis.com/HESxeTbDliKKvec2/arcgis/rest/services/OpenData_ParcelPolygons/FeatureServer/0
- St. Louis County parcel data, owner name: https://services2.arcgis.com/w657bnjzrjguNyOy/arcgis/rest/services/Pardata_Juris/FeatureServer/1
- City of St. Louis Assessor public parcels, owner name: https://maps8.stlouis-mo.gov/arcgis/rest/services/ASSESSOR/Assessor_Public_Parcels/MapServer/11
- Oklahoma County tax parcels, owner name: https://services8.arcgis.com/euhkr1dAJeQBIjV0/arcgis/rest/services/TaxParcelsPublics_view/FeatureServer/0
- Tulsa County Assessor parcels via INCOG, owner name: https://map11.incog.org/arcgis11wa/rest/services/Parcels_TulsaCo/FeatureServer/0
- Canadian County Assessor parcel data, owner name: https://services2.arcgis.com/0NjdXxmJp53hZWPd/arcgis/rest/services/ParcelDataService_2_view/FeatureServer/3
- City of Sioux Falls property parcels, CC BY 4.0, owner name: https://gis.siouxfalls.gov/arcgis/rest/services/Data/Property/MapServer/1
- Rapid City and Pennington County tax parcels, grantee name: https://gis.rcgov.org/server/rest/services/OpenData/TaxParcels/FeatureServer/0
- Scott County, Iowa, cadastral parcels, deed holder name: https://services.arcgis.com/ovln19YRWV44nBqV/arcgis/rest/services/Cadastral/FeatureServer/3
- City of Atlanta tax parcels, owner name: https://gis.atlantaga.gov/dpcd/rest/services/AdministrativeArea/TaxParcel/MapServer/0
- DeKalb County property appraisal parcels, owner name: https://dcgis.dekalbcountyga.gov/hosted/rest/services/PropertyAppraisal/Parcels_IASWorld/FeatureServer/0
- Gwinnett County parcel owners: https://services3.arcgis.com/RfpmnkSAQleRbndX/ArcGIS/rest/services/Property_and_Tax/FeatureServer/7
- Bernalillo County Assessor parcels via the City of Albuquerque, owner name: https://abqgis01.cabq.gov/arcgis/rest/services/agis/BaseMapLayers/MapServer/5
- Doña Ana County Assessor parcels, owner name: https://services7.arcgis.com/JMIoqakAkedEx0oU/arcgis/rest/services/DAC_Parcels/FeatureServer/0
- City of Santa Fe parcels, owner name: https://gis.santafenm.gov/server/rest/services/Public_Viewer/MapServer/126
- Washoe County parcels, owner name: https://wcgisweb.washoecounty.us/arcgis/rest/services/OpenData/OpenData/MapServer/0
- Laramie County Assessor parcels, owner name: https://maps.laramiecounty.com/arcgis/rest/services/features/CountyBaseMapFeatures/MapServer/2
- Indianapolis and Marion County parcels with owner information: https://gis.indy.gov/server/rest/services/MapIndy/MapIndyProperty/MapServer/10
- Cass County, North Dakota, tax parcels, owner name: https://gisweb.casscountynd.gov/arcgis/rest/services/OpenData/OpenData/FeatureServer/7
- Prince William County parcels with CAMA, owner name: https://gisweb.pwcva.gov/arcgis/rest/services/GTS/Cadastral/MapServer/5
- Snohomish County Assessor parcels, owner name: https://gis.snoco.org/host/rest/services/Hosted/CADASTRAL__parcels/FeatureServer/0
- Spokane County tax parcels via the City of Spokane, owner name: https://services.arcgis.com/3PDwyTturHqnGCu0/arcgis/rest/services/CRM_WM_Dynamic_HostedTest/FeatureServer/8
- Clark County taxlots via the City of Battle Ground, owner name, outside the city: https://services6.arcgis.com/EryudxPhATqan49t/arcgis/rest/services/Taxlots_OutsideBG/FeatureServer/0
- Clark County taxlots via the City of Battle Ground, owner name, inside the city: https://services6.arcgis.com/EryudxPhATqan49t/arcgis/rest/services/Taxlots_InsideBG/FeatureServer/0
- Thurston County parcels, owner name: https://tconline.co.thurston.wa.us/server/rest/services/Common_Layers/Parcels/FeatureServer/4
- Yakima County Assessor taxlots, owner name: https://maps.yakimacounty.us/server/rest/services/Assessor/Taxlots/MapServer/2
- Whatcom County Assessor tax parcels, title owner name: https://wcgis.whatcomcounty.us/arcgis/rest/services/EnterprisePublishing/WhatcomCo_Property/MapServer/2
- Benton County parcels and assessment, owner name: https://services7.arcgis.com/NURlY7V8UHl6XumF/arcgis/rest/services/Parcels_and_Assess/FeatureServer/0
- Skagit County Assessor tax parcels, owner name: https://geo.skagitcountywa.gov/server/rest/services/Assessor/PropertyMap/MapServer/5
- Grant County parcel owner names, title owner, October 2023: https://services2.arcgis.com/hQZvdtFxRzJpMtdS/arcgis/rest/services/Parcel_Owner_Names/FeatureServer/0
- Island County Assessor parcels, taxpayer name: https://services6.arcgis.com/Q2crTJYujvn27IJC/arcgis/rest/services/Parcels/FeatureServer/0
- Chelan County assessor information via the City of Wenatchee, owner name: https://services1.arcgis.com/yRJwhpord26CsXKm/arcgis/rest/services/Public_Assessor_Information/FeatureServer/0
- Clallam County parcels, owner name: https://services8.arcgis.com/noCZ2SM2C0rVag8y/arcgis/rest/services/Parcels_agol/FeatureServer/4
- Mason County public map viewer parcels, owner name, January 2024: https://services2.arcgis.com/jJDDJN0XbP5tQU8H/arcgis/rest/services/Public_Map_Viewer/FeatureServer/18
- Walla Walla County tax parcels, owner name: https://services8.arcgis.com/COL6rRPkF9w28VGX/arcgis/rest/services/Tax_Parcels/FeatureServer/0
- Kittitas County water bank assessment layer, owner name, 2022: https://services.arcgis.com/eSnyVpqwqWBADfzp/arcgis/rest/services/Final_Assessment_Layer/FeatureServer/0
- Pend Oreille County parcels, owner name: https://services1.arcgis.com/o3wuEYcU5N00WpI1/arcgis/rest/services/PendOreilleCountyParcels/FeatureServer/0
- Skamania County parcels, owner name: https://services3.arcgis.com/uKh72TYBlxpm42Cm/arcgis/rest/services/Parcel/FeatureServer/0
- Lincoln County, Washington, parcels, title owner name, publisher not stated: https://services3.arcgis.com/caAn57sZq4ktyly4/arcgis/rest/services/Parcel/FeatureServer/0
- King County parcels and values: https://gismaps.kingcounty.gov/arcgis/rest/services/Property/KingCo_PropertyInfo/MapServer/2
- King County publicly owned lands, public taxpayers only: https://gismaps.kingcounty.gov/arcgis/rest/services/Property/KingCo_PropertyInfo/MapServer/7
- King County sales in the last three years, buyer names: https://gismaps.kingcounty.gov/arcgis/rest/services/Property/KingCo_PropertyInfo/MapServer/3 (King County GIS terms allow copying and use, not sale)
- San Diego County Planning and Development Services, assessor parcels, owner name: https://gis-public.sandiegocounty.gov/arcgis/rest/services/PDS/PDS_Layers/MapServer/0
- San Bernardino County parcels, permit system layer, owner name: https://services.arcgis.com/aA3snZwJfFkVyDuP/arcgis/rest/services/Accela_Master_pp/FeatureServer/0
- County of El Dorado parcel layer, owner name, November 2022: https://services.arcgis.com/UHg8l1wC48WQyDSO/arcgis/rest/services/2021_Parcel_Layer/FeatureServer/0
- Mendocino County Planning and Building Services, assessor parcels, owner name: https://services8.arcgis.com/vVsGmpWOxUEQGPFl/arcgis/rest/services/Assessors_Parcels/FeatureServer/0
- Mariposa County parcels, owner name: https://services2.arcgis.com/wEula7SYiezXcdRv/arcgis/rest/services/Mariposa_County_GIS_TylerTech_FEATURE_SERVICE/FeatureServer/0
- LA County Regional Planning, assessor parcels, owner name: https://arcgis.gis.lacounty.gov/arcgis/rest/services/DRP/ESGV_Base_Layers/MapServer/81
- Contra Costa County owners, City of San Ramon mailing layer: https://gis.sanramon.ca.gov/server/rest/services/Basemaps/Mailing_Parcels_DBView/MapServer/0
- City of Oakland parcels, owner name inside Oakland: https://services.arcgis.com/9tC74aDHuml0x5Yz/arcgis/rest/services/Parcel_join_to_Creek_layer/FeatureServer/0
- Government of Prince Edward Island property parcels, PID and no name: https://gis.princeedwardisland.ca/server/rest/services/property_parcels/FeatureServer/0
- Esri, Impact Observatory, and Microsoft Sentinel-2 10 m land cover: https://ic.imagery1.arcgis.com/arcgis/rest/services/Sentinel2_10m_LandCover/ImageServer/identify
- Esri copy of FEMA flood zones, reduced set: https://services.arcgis.com/P3ePLMYs2RVChkJx/ArcGIS/rest/services/USA_Flood_Hazard_Reduced_Set_gdb/FeatureServer/0/query
- ISRIC SoilGrids 2.0: https://rest.isric.org/soilgrids/v2.0/properties/query
- Bureau of Indian Affairs land areas, hosted copy: https://services3.arcgis.com/OYP7N6mAJJCyH6hd/ArcGIS/rest/services/BIA_AIAN_LAR_Layers/FeatureServer/0/query
- Natural Resources Canada, Aboriginal Lands of Canada legislative boundaries: https://proxyinternet.nrcan.gc.ca/arcgis/rest/services/CLSS-SATC/CLSS_Administrative_Boundaries/MapServer/0/query
- Esri geometry service, used to reproject a point when a parcel service asks for it: https://utility.arcgisonline.com/arcgis/rest/services/Geometry/GeometryServer/project
- USGS PAD-US 4.1 fee layer: https://edits.nationalmap.gov/arcgis/rest/services/PAD-US/PAD_US_4_1/MapServer/0/query
- Open-Meteo archive (ERA5): https://archive-api.open-meteo.com/v1/archive
- Overpass, OpenStreetMap: https://overpass.kumi.systems/api/interpreter, https://overpass.openstreetmap.fr/api/interpreter, and https://overpass-api.de/api/interpreter
- USGS 3DEP point elevation: https://epqs.nationalmap.gov/v1/json
- Open-Meteo elevation (Copernicus 90 m): https://api.open-meteo.com/v1/elevation
- Natural Earth borders: https://d2ad6b4ur7yvpq.cloudfront.net/naturalearth-3.3.0/
- Nominatim address search: https://nominatim.openstreetmap.org/search
- Imagery: Esri World Imagery, https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}
