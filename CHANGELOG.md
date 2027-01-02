# Changelog

## 0.180 — A finished run cannot be started again by accident

- **When a run has finished, a green *Finished* takes the place of its buttons** (*Start*, *Start all stages*, *Stop*): on *Run pipeline*, *Apply to text*, *Translate* and in the window *Render book*. Until now *Start* was ready again at once.
- **To run it again**, go to another screen and come back; *Render book* is closed and opened again. Pressing the icon of the same screen does not bring the buttons back. A run that ended while you were on another screen shows *Finished* when you come back.
- A run that failed or that you stopped can be started again at once, as before.
- Nothing has to be done again.

## 0.179 — A run no longer stops at a corrected last word

- **The OCR correction (stage 5) stopped with an error** (*list index out of range*) after a page was read again, when you had corrected the last word of a text and the new text ends just before that word. This happened with a register that was read as running text before and now has one text per entry. Such a correction is set aside and listed, like others whose place is not certain.
- **To be done again**: a run that stopped with this error. Start it once more; finished pages are kept.

## 0.178 — Tables of contents in two columns, and lists that keep their form

- **Lists in two columns are recognised and read column by column**, also when they follow the alphabet and their page numbers do not rise. Until now such a page was read as running text, with the rows of dots as rubbish between the names.
- **Rows of dots are never read as letters**: they are measured and drawn again. Several page numbers of one entry (*49, 50*) stay together; words among them (*146 bis einschließlich 152*) are translated.
- **Nothing on such a page is dropped in silence**: a library's stamp is kept as a picture, and print that belongs to no entry is read as well or listed in the log.
- **Pictures on such pages are left out of the search** for entries and numbers.
- **The form comes before the space.** A longer translation no longer squeezes an entry (6 % smaller at most) or runs over the next one: it gets another line, and everything below moves down, each number and its dots with its entry. First the free space of the page is used (and, if that is enough, rows a little closer together), then the next column; what still has no place goes on an added page with the same columns.
- **Neighbouring pages of contents are one block**: they share one type size, a longer page runs on into the next, and only the last one gets an added page. The short end of a table of contents is recognised by the page beside it, when both are read in one run (not where you drew text areas by hand).
- Entries you moved by hand stay where you put them.
- **To be done again**: scans with such a page that was read as running text. Versio names them when you open *Run pipeline*; *Redo changed pages* reads them again. Other tables of contents only have to be rendered again.

## 0.177 — Three equal corrections in a row count for the rest of the book

- **The same correction three times in a row is made in every later marked word that reads the same**: red, amber and blue ones. Until now only red and amber words followed a correction; a word Versio had corrected itself (blue) had to be written again every time. The red and amber ones still follow the first correction already.
- **Pages read later get them, too**: after a run, and when a project is opened, new pages are corrected with what you corrected three times before. Until now they came with all the old mistakes.
- **It does not matter how you correct**: *Write*, *Mark as correct* on a light green word, *Replace with* in the right-click menu, and typing in the text of the page all count.
- The words are light green until you confirm them, and the message says how many there are and on which pages. A word you corrected otherwise, accepted as it is or put back ends the row.
- **A word you put back stays**: *Put … back here* is remembered, and the word is not corrected forward again. It now works for blue words, too.
- Words without a mark are left alone: they are in the dictionary, and a quotation in old spelling (*dieser* → *diser*) would otherwise change the whole book.
- Nothing has to be done again. Projects with such corrections may get a few light green words when they are opened.

## 0.176 — A redo leaves new pages alone

- ***Redo changed pages* and *Redo chosen pages* read only those pages.** New scans in the folder are left for later; before, every run read them as well. The yellow text on the run screen and the table before *Start all stages* say which ones wait, and *Process new pages* reads them.
- A page of the book that a stopped run did not finish is still read with every choice: without it the page would be missing from the book.
- On the command line this is `--only-redo` together with `--redo`; without it `--redo` works as before.
- Nothing has to be done again.

## 0.175 — How many new pages a run processes

- **The run screen says how many new pages there are**: below the first choice, in yellow, for example *34 pages to process: 0101-0134*. Scans that a stopped run did not finish are counted, too; those left out of the book are not.
- **Clearer names**: *Keep finished spreads* is now *Process new pages*, and *Keep finished spreads, but redo* is *Redo chosen pages*. They do the same as before: finished pages are kept, and new ones are processed with each of these choices, which is now said as well.
- **Pages or spreads, as the project says**: a project with one page on a scan reads *pages* on this screen and in its questions, one with two pages on a scan *spreads*, one with parts of pages *scans*.
- Nothing has to be done again.

## 0.174 — The open project is marked in Projects

- **The list in *Projects* shows which project is open**: a dot in front of its name, and *Open now* beside its details. Its button is *Go to its pages* instead of *Open*; a double click goes there, too, instead of opening it a second time.
- **The two *Move or rename…* buttons** no longer touch each other when the folders are short enough for one line.
- Nothing has to be done again.

## 0.173 — A project manager

- **New screen *Projects***, the topmost icon at the left (Cmd+0). It is there without an open project, too. Two lists, *Ongoing* and *Finished*: every new project is among the ongoing ones by itself, the recent ones are there from the start, and *Add existing…* brings in others. *Remove from list* leaves the files alone.
- **What is known of a project**: how far it is, pages, scans and texts, the cost of the translation, the PDF, disk space of the project and of the scans, both folders, and a field for **notes**, which are kept in the project.
- **Cost of the translation**: from now on every request is noted in the project (`spending.jsonl`), also of a run that was stopped. What was spent before is estimated from the length of the translated texts and marked as such. With a Claude subscription it is the price of the tokens, not money that was billed.
- ***Move or rename…* for the folder of the project and the folder of the scans.** All projects that use the folder and the list of recent projects are changed to the new place. To another disk the folder is copied, every file is compared, and only then the original is removed.
- **Finished projects** are not edited: they can be looked at, rendered, and put back with *Reopen*. Opening one from the recent projects leads to the list.
- ***Clear project data…* for finished projects** removes the page images in full resolution, test pictures, comparisons and drawn pages. The translation, all JSON files with your corrections, the cut-out illustrations and the PDF stay. Each page image is first made again from its scan and compared; one that does not come out the same is kept. The page images can also be kept.
- ***Render…* for finished projects** opens the pages to turn and zoom, without anything that edits, and makes the PDF. If the page images were removed, Versio asks, makes them again from the scans and shows how far it is. A scan that was changed meanwhile is noticed. When the window is closed, it offers to remove them again.
- Nothing has to be done again.

## 0.172 — Copy text from the status bar

- **A right click on the status bar copies its text**: *Copy message* takes the whole message, also when it is cut off on the screen; on the upper line, *Copy* takes the figure under the pointer, such as a folder; *Copy everything* takes all figures and the last messages. A plain click still opens them as a list, where a part can be selected; a right click there copies, too.
- **The status line of *Render*** and the line below the text in its text window have *Copy message*, too.
- Nothing has to be done again.

## 0.171 — A wheel while the book is laid out, and back from Scan settings to Render

- **A turning wheel in the status line of *Render***, like the one at the foot of the main window, while the book is loaded and laid out, two blocks are joined or split, or a text is translated.
- **Closing *Scan settings* that were opened from *Render* no longer ends the program.** They are a part of the main window, so its close button ended Versio. Now it leads back to *Render*; changes that are not saved are asked about first. Otherwise the button ends the program as before.
- Nothing has to be done again.

## 0.170 — A lighter logo

- **The logo at the foot of the window** has thinner lines: the book and both letters. The arrow and the icon in the Dock stay as they were.
- Nothing has to be done again.

## 0.169 — From a page in Render to the settings of its scan

- **New button *Scan settings…* in *Render***, at the top, while one page is shown. It opens *Scan settings* in the main window at the scan of that page. With several pages at once the button is not there.
- Nothing has to be done again.

## 0.168 — Pages of one size when several are shown

- **Several pages at once in *Render***: with the page position *centered* all pages have one size, but a page whose scan is larger or smaller than the others was given a place of another size. It stood beside its frame, or ran over the page numbers and into the next page. Now every page has the place it needs. *Fit* for a single page is right for such pages, too.
- **A list in small print is no longer set too large.** The program measures from the lines of text how large a scan is. Small print with close lines, as in a list of contents or of the illustrations, looked like a page that was scanned smaller, and its text and margins came out up to a quarter too large; widely spaced lines had the opposite effect. When the sheet is as high as the others of the book, its scale is now that of the book.
- No scan has to be read again. Run *Render* again for books with such pages.

## 0.167 — Invalid blocks are noted briefly in the list of scans

- **The list in *Scan settings* notes invalid blocks at the end, as *5 inv***, after what else is set for the scan: *straightened L 1°, R 0.5°, 2 text areas, 5 inv*.
- Nothing has to be done again.

## 0.166 — Blocks the program found can be changed in Scan settings

- **A click on any block in *Scan settings* selects it**, also one the program found itself. The panel at the right shows what it is, how many lines it has and how surely they were read; the text is shown under the scan. *Kind*, *Direction* and *Font* can be changed there. A changed block becomes an area marked by hand.
- **New tick *Invalid block: not part of the book*.** It takes out what is not part of the book: a stamp, a stain read as text, a shadow taken for a picture. The block is removed from the page before anything is read, so it is not translated, not printed and not found again. In *Scan settings* it is crossed out in red; without the tick it is back. It works for areas marked by hand as well, e.g. one drawn around a page number.
- *Kind* can now also be *picture*, and a picture can be made text.
- *Claude Help!* leaves invalid blocks alone.
- To use it: change the blocks, *Save*, and run the pipeline with *Keep finished spreads*. Only the scans you changed are read again.

## 0.165 — Block width is the width, and titles are not hyphenated

- **No word of a title page is divided at the end of a line any more.** Until now only texts read as *heading* were safe; a book title read as an ordinary paragraph could get a hyphen ("nie-mieckiego"). When the words do not fit whole, the lines get wider or the letters a little smaller. Only a word that does not fit in any way is still divided.
- **_Block width_ in *Render* now sets the width of a title, heading or caption**, as it already did for a paragraph. Before, it was only the largest width allowed: the text took the narrowest width in which it fitted, so a larger value often changed nothing. A wide block stops at the edge of the sheet.
- To do again: only *Render*. Look at blocks with a *Block width* of your own, as they can be wider than before.

## 0.164 — Spreads in the view with several pages, and every page appears

- **With 2 × 2 pages a left page is always in the left column and its right page beside it.** Beside a page that stands alone, such as the cover, a place can stay empty.
- **The view starts at the page you were on**, or at the left page of its spread when it is a right page. With three columns (2 × 3, 3 × 3) the pages follow each other, as pairs do not fit into three columns; there, too, the first page is never the second half of a spread.
- **"Page … cannot be drawn: index -1 is out of bounds" in *Render* is gone.** A very small piece of a page, such as a speck or a thin line, was less than one pixel high when the page was drawn small, and the whole page stayed empty. It is now drawn at least one pixel high.
- Nothing has to be done again; rendered books are not affected.

## 0.163 — Several pages at once in Render

- **Three new icons in *Render*, right of 1:1, show 4, 6 or 9 pages at once** (2 × 2, 2 × 3, 3 × 3), to look through the book for larger faults. The pages appear one after the other.
- **A double click opens a page** as large as the window; an icon brings the pages back. A click only selects a page: the list and the panel at the right show its values.
- The mouse wheel, Page up / down and the arrows go to the next pages. The rebuilt pages are shown, or the scans with *Original*. *checks* marks text that collides or does not fit, as on a single page.
- Nothing has to be done again.

## 0.162 — The wheel goes on to the next page when zoomed in

- **In *Render* the mouse wheel goes through the book also when the page is zoomed in**: it moves the page, and when the page is at its bottom the next notch shows the top of the next page (upwards: the bottom of the page before). The zoom stays the same.
- Nothing has to be done again.

## 0.161 — The mouse wheel turns the pages in Render

- **In *Render* a notch of the mouse wheel goes to the next or the previous page** while the whole page is shown. When the page is zoomed in, the wheel moves it as before, and Ctrl or Cmd with the wheel zooms. Two fingers on a touch pad do not turn pages.
- Nothing has to be done again.

## 0.160 — A title above text that goes on from the page before

- **A title printed above the rest of a paragraph stays above it.** Where a page has a picture, its title, and below that the end of a paragraph from the page before, the rendered page showed the text first and the title under it.
- **Letters "read" on blank paper are left out.** Print showing through from the back of the sheet was sometimes read as a few letters. They could become the first line of a paragraph and pull it up beside the picture. Now a line counts only when there is ink in its place.
- **What has to be done again:** nothing for the titles, only *Render*. The scans with such letters in a text are named in *Run pipeline*, and *Redo changed pages* reads them again; after that *Translate* for the new texts.

## 0.159 — A table on the Translate screen

- **The warning on the *Translate* screen is a table**, like the one before *Start all stages*: how many texts are translated again or for the first time, why, and how many stay as they are. The question after *Start* shows the same table.
- **It follows what you choose for this run**: with *Translate again* it shows that the whole book is sent; with some pages, or when only glossary candidates are collected, the counts of the whole book are not shown.
- *Translate again* for the whole book asks once, not twice.
- Nothing has to be done again.

## 0.158 — A table before all stages start

- **The question after *Start all stages* shows a table** instead of a block of text: how many scans are read again, read for the first time or kept, and which ones; then how many texts are translated again or for the first time, why, and how many stay as they are.
- **It also says how many texts stand on the scans that are read again**, because those whose German text comes out different are translated again, too.
- The question comes in the same cases as before. Nothing has to be done again.

## 0.157 — Titles and short texts that were missed

- **When a page has been read, the program looks for what is left over**: ink that looks like text and that no line accounts for. Each such place is read on its own, in several ways, until something readable comes out. So a short name beside or under a picture (*Zodel*, *Schloß*) is no longer lost; the first search left out every text narrower than about a word. A single word lost inside a line goes back into its line, and a line that was hardly readable gives way to a better reading.
- **A short text that was read well is no longer thrown away as dirt.** Until now every text much narrower than the others on its page was left out (grey in *Correct words* with strong markings), however well it was read.
- **Text in larger letters that stands apart is a heading**, also in small letters, beside a picture and in up to four lines. It keeps its place, and the text of the page before goes on below it.
- What looks like text and cannot be read is named in the log of the run, with its place.
- Reading a page takes longer where something was missed.
- **What has to be done again:** the scans with such a text. *Run pipeline* names them, and *Redo changed pages* reads them again; after that *Translate* for the new texts.

## 0.156 — Recent projects on the start page, icons for pages and zoom

- **Without an open project the start page lists the recent projects** below *New project* and *Open project*, with the name of the book and its folder; a click opens one. It is the list of *File › Open recent*, and *Clear list* in the settings empties both.
- **The buttons for the previous and next page and for the zoom are icons** like those of the bar at the left, in *Correct words*, *Scan settings* and *Render*. Their name and key are shown while the pointer is on them.
- **The two status lines at the foot of the window have a ground of their own**, each a rounded strip in a new quiet colour that every colour scheme has. Without a project they show the version and what to do.
- **The program icon in the foot is larger.**
- Nothing has to be done again.

## 0.155 — The last line of a paragraph is no footnote

- **The last line of a paragraph near the foot of the page is no longer taken for a footnote.** The program judged the size of a line by the boxes around its words, which are lower for *das* or *land* than for *auch* or *schönen*; a short line could so pass for smaller print. Now such a line stays in its paragraph when it follows at the normal distance, has no note mark and its small letters are as high as those of the text. Real footnotes are found as before.
- **A page number is no longer lost because of dirt below it** at the edge of the sheet that was read as text.
- **What has to be done again:** the scans with such a line. *Run pipeline* names them, and *Redo changed pages* reads them again; after that *Apply* and *Translate* for the changed paragraphs. A missing page number comes back with any run of the pipeline.

## 0.154 — Decisions about illustrations stay when scans are added

- **An illustration that was removed or turned into text stays so when new scans are added in front of it or between the others.** The decision was looked up by the number of the scan, which shifts then; now it is found by the file name of the scan and the place of the picture. This goes for the decisions made so far, too. The translation of a picture turned into text goes with it.
- A decision whose picture is not there any more no longer stands in the way of one about another picture that got its number.
- Nothing has to be done again.

## 0.153 — Clearing the list of recent projects

- ***Settings › Program* has *Recent projects* with *Clear list***: it empties *File › Open recent* at once. The projects themselves are not touched; one that is opened again is back in the list.
- The documentation says how a project folder is moved (`docs/GUI.md`, section 3): move it, then open it at its new place. Nothing has to be done again.

## 0.152 — Sparks on the Render icon

- **The *Render* icon in the bar at the left has three sparks**, one large and two small, that rise from the open corner of the sheet: a new edition is made there. Lines and colours are those of the other icons. Nothing has to be done again.

## 0.151 — A sample of every font in the font settings

- ***Settings › Fonts* shows a sample beside each font**: the default font, bold, italic and the three alt fonts, next to the *…* button. It is written with the two words from the scan above, so that font and print can be compared, and all fonts have the same size.
- The samples follow what is chosen at once, the font set too. A blank field shows the font that is used for it. Nothing has to be done again.

## 0.150 — Words from the book in the font settings

- ***Settings › Fonts* shows two long words from the scan**: one in capitals and one in small letters, from a page chosen at random, to compare a font with. *Another page* shows others.
- Books in Fraktur, and some others, have no long words in capitals. There a word of the text with many different letters is **put together from the book's own capital letters**, cut from the beginnings of words; the line below says so. Nothing has to be done again.

## 0.149 — The project name stands out

- **The name of the project at the top of the window** now begins with *Project:* and has a colour of its own in each colour scheme: one that goes with the lead colour of the scheme but is not the same. It is shown so on every screen. Nothing has to be done again.

## 0.148 — The files are called Versio too

- **Folders and files have the new name**: `src/booktrans/` is `src/versio/`, `booktrans.py` is `versio.py`, the icons and all documents say Versio. Earlier entries of this changelog keep the names of their time.
- **Make the app again** after the update, with the program closed: `python3.12 macos/make_app.py`. The present Versio.app looks for the earlier folder and will not start.
- **Your settings, recent books and glossary are kept.** Settings are read from `~/.booktrans_gui.json` once and then saved in `~/.versio_gui.json`. A glossary in `~/BookTrans/glossary` is used on where it is; only new installations use `~/Versio/glossary`.
- **Environment variables** begin with `VERSIO_` instead of `BOOKTRANS_` (`VERSIO_GLOSSARY`, `VERSIO_CONFIG`, `VERSIO_FONTS`); the earlier ones are no longer read.
- **What keeps the name BookTrans**: the repository on GitHub, the marks inside project files and the ID of the Mac app, so that every existing project opens as before. Nothing has to be done again in the books.

## 0.147 — The printed x in the Fraktur primer

- **x as the books print it**: the primer had x only in the typeface of today, where it has a bar through the middle. Now it also shows the x of two of the three books: with a thin straight tail (Landbaukunst) and with a small curled hook (Kunstdenkmäler), both without the bar.
- **r and x** are explained better: the body is the same, only x has something below the line. Nothing has to be done again.

## 0.146 — A Fraktur primer, Write goes on by itself

- **New window: Fraktur primer.** Open it with *Fraktur…* in *Correct words* (or in the *Help* menu) and keep it beside the page. It shows capitals, small letters, ligatures and digits as they are really printed in three books, each in another typeface, and beside them a typeface of today.
- **A word in Fraktur**: the word you are correcting is shown in the type of the three books, to compare it with the page. It follows you from word to word, and you can type any other.
- **Easily confused**: ſ and f, B and V, N and R, ch and ck, tz and ß and others side by side, with what tells them apart. A click on a letter also shows words with it from the book that is open, when that book is in Fraktur.
- **Write goes on to the next word**: the word turns green and stays for a second, then the next word to check is shown, also on a later page. Press Return again to go on at once. If you do something else meanwhile, it stays where you are.
- **New icon**: a Fraktur A and an A of today on the pages of the book instead of lines, and a thick indigo arrow from one to the other; the same in the logo at the foot of the window. The dark background is lit softly from above, like the icons of macOS. For the icon of the app run `python3.12 macos/make_app.py` again; nothing else has to be done again.

## 0.145 — Versio

- **The program is now called Versio**, Latin for a version or a translation: in the windows, the menus, the messages and as the Mac app, `Versio.app`.
- **What keeps the name BookTrans**: the repository on GitHub and its folders, your settings, the central glossary (`~/BookTrans/glossary`) and the files of the projects. So nothing is lost and nothing has to be done again.
- **To get the new app** run `python3.12 macos/make_app.py` again with the program closed. It makes `Versio.app` and removes the earlier `BookTrans.app` from the same folder. macOS may ask once more for access to your folders. If BookTrans was kept in the Dock, remove it there and add Versio.
- **New icons in the bar at the left**: *Run pipeline* has connected blocks and an arrow down, *Correct words* a Fraktur A, *Translate* a Fraktur A, an arrow and a modern A, *Scan settings* the letters OCR below the crop marks.

## 0.144 — More colours, a new icon

- **Six more colour schemes**, all calm: *Sage* and *Sand*, two greys a little lighter than *Graphite*, with soft green or sand-coloured buttons and ticks; *Ocean* (blue), *Indigo*, *Lagoon* (blue-green) and *Dusk* (blue-purple). Choose in *View › Colours* or in *Settings › Program*.
- **A new icon and logo**: the book is light grey, the lines of text are light yellow on the left page and light blue on the right one; the arrow stays as it was.
- **The logo while something runs**: the left page lights up, then the arrow from its start to its head, then the right page, softly one after the other.
- For the new icon of the Mac app run `python3.12 macos/make_app.py` again. Nothing has to be done again in the projects.

## 0.143 — BookTrans opens in front

- **The window comes to the front when the program starts** and has the keyboard, also when it is started from a terminal or when another program became active while BookTrans was loading (macOS).
- `BookTrans.app` does not have to be made again, and nothing has to be done again in the projects.

## 0.142 — A new look, fourth part: Correct words and Scan settings

- **The touch pad works on every page picture** (*Pages*, *Correct words*, *Scan settings*, *Render*): pinch to zoom where the pointer is, two fingers to move in any direction, a double tap with two fingers for near and back to the whole page. The wheel with Cmd or Ctrl now zooms at the pointer too.
- **Correct words is a screen of the main window**: the page at its full height, and beside it the word you correct: as printed (enlarged), the box, *Write*, *Mark as correct*, *Previous*, *Next*. Below it is a **list of all marked words of the page**; click one to go to it. *Next* without a chosen word takes the first one to check.
- The text of the page (JSON) is a tab beside the words. One page is corrected at a time; you are asked before unsaved text is left. The page list follows.
- **Scan settings is a screen of the main window**: the scans at the left, the tools under the scan, all settings in a panel at the right. *Save* (Cmd+S) stores them and you stay; *Revert* drops what is not saved. Changes stay while you look at another screen; starting the pipeline or closing the project asks about them.
- What is under the pointer, the counts of the page, the zoom and all messages are in the foot of the window.
- The frame around the chosen word can be seen in the light colours too.
- Only *Render* still has windows of its own; it is next. Nothing has to be done again.

## 0.141 — A new look, third part: screens and the foot

- **Run pipeline, Apply to text, Translate, Settings and Glossary are screens of the main window** instead of windows. They keep what you chose while you look at another one. The choices are at the left, the log is at the right, with warnings and errors in colour.
- **The foot of the window** is the one place that reports. The first row has the figures that matter for the screen you are on, the second says what happens or what is to be done, and which step is next (click it to go there). Warnings are amber, errors red. Click the foot for all figures, the folders and the last messages as text to copy. *Details* and the line under the page list are gone; what they said is here.
- **Progress**: a turning wheel, a bar with percent and the time that is left, for the pipeline, the OCR correction, the translation, the glossary candidates and the final render. A run is seen from every screen.
- **A new logo** in two soft neon colours, also in the lower right corner; a light goes along its arrow while something runs. For the icon of the Mac app run `python3.12 macos/make_app.py` again.
- **An icon in the bar only shows its screen**: *Apply to text* starts with *Start* there. While one program runs, the other screens can be looked at but not started.
- Closing the program or the project **asks** when a program is still running.
- *Correct words*, *Scan settings* and *Render* still have windows of their own; they are next. Nothing has to be done again.

## 0.140 — A new look, second part: the bar at the left

- **A bar with icons at the left** instead of the row of steps: *Pages*, the five steps, *Scan settings*, *Glossary* and *Settings*. The name of an icon and how the step stands are shown while the pointer is on it. A **number** says how much there is to do, a **dot** is the next step, a **tick** is done, a dimmed icon waits for an earlier step, and an **arc turns** around a step that is running.
- **The page first**: beside the list you see the selected page with its marks; the JSON views are tabs behind it. A double click on the page opens the correction. Before the first run the scan itself is shown.
- **Less noise in the list**: no zeros, and the colours of the marks are in the headings. The folder, the sizes and the other facts are under *Details* (remembered).
- **Cmd+1 to Cmd+9** for the entries of the bar (menu *View*).
- *Translated* no longer counts translations of texts that are gone ("65 of 60").
- The steps still open their own windows; they move into the main window with the next parts. Nothing has to be done again.

## 0.139 — A new look, first part

- **Three colour schemes**: *Ink* (black, the new default), *Graphite* (dark grey) and *Paper* (light). Choose in *View › Colours* or in *Settings › Program*; the open windows change at once and the choice holds for all books.
- **Flat controls**: rounded buttons, fields, boxes and tabs without 3D edges, thin scroll bars, no frames around lists. The button that does the main thing of a window has the colour of the scheme.
- **No title bar to be seen** on the Mac: it has the colour of the window. The main window shows no title there, because the name of the book is below it.
- The colours on the page image (marks, blocks, checks) are the same in every scheme.
- Nothing has to be done again. This is the first of five parts; the plan is in `docs/design/INTERFACE.md`.

## 0.138 — The font of a marked text area

- A **text area marked by hand** can be read in another font than the rest of the book (*Scan settings*, the third list beside the area): *Antiqua* on the title page of a book in Fraktur, or the other way round. *Read now* shows at once which one reads better.
- Run the pipeline with *Keep finished spreads*: only the scans where you changed a font are read again.

## 0.137 — Lines that stand alone are not joined, strong block markings

- A **line alone on a page** ("Verlag: …" at the foot of a title page) was taken to go on with the first line of the next page. Both were translated as one text and set on the first page; the second line was missing. Now a line only goes on overleaf when other lines of its size show that it really reaches the edge of the column.
- A line that opens with a label (*Druck: …*, *Auskunft: …*) begins a text of its own.
- A word broken at the end of a page does not go on with a number.
- Run the pipeline with *Keep finished spreads*, then translate; nothing has to be read again.
- **Strong markings** (*Scan settings*, beside *Show what was found*) draws the blocks the program found with solid lines instead of thin dotted ones, one colour for each kind: text, heading, caption, footnote, contents entry, picture. Grey is what is not translated and stays as printed. A legend above the scan names the colours. The tick is remembered.

## 0.136 — Joining text blocks, no picture in a dark corner

- **Join to previous** and **Join to next** (render window, *Block* tab) make one paragraph of a text that was cut into pieces, also over a page break. The join holds for the whole project: OCR text, OCR correction, translation and render. Corrected words stay corrected.
- The two translations stand one after the other until the paragraph is translated again; it counts as *to do* in *Translate*. A Polish text you corrected by hand is kept. Sizes and widths set for the pieces are put aside.
- **Split again** takes back the last join, with everything that belonged to the pieces.
- Joins are kept when the pipeline runs again (`review/block_joins.json`). When a page is read again and the pieces are not there any more, the join is left out.
- **A dark corner of the sheet is no picture any more.** Where the paper itself lies in shade, the program used to take it for a photograph, cut off the ends of the lines there and split the paragraph beside it.
- *Run pipeline* names the scans where this happened and offers to read them again. Only these: *Redo changed pages*. Pictures removed by hand there need nothing more.

## 0.135 — Added pages in the page list

- In the render window every **added page has a row of its own** in the page list, in the order of the finished book: *210*, *210+*, *210+*, *212*. It has the fit of the page its text comes from, and its own number of lines. Before, all of them were shown side by side under *210*.
- An empty page of the original that took the text (0.134) is listed as *210+* too. Before, page *211* showed the middle one of the three pages a second time.
- A click on the text of an added page selects its paragraph, as on any other page. *Previous* and *Next* go through the added pages. The scan beside an added page is that of the page its text comes from; size and letter-spacing typed there are those of that page.
- Only the window has changed: the finished book is the same.

## 0.134 — No empty page before an added one

- When the text of a left page overflows and the **right page beside it is empty** in the original, the text goes on on that page, with the number and the plus sign of an added page (*208*, *208+*). It used to stay empty, and the text went on after it. Only what that page cannot hold gets an added spread.
- The number on an added page stands at the edge of its text, also when the page it comes from was scanned a little further to the side.
- Render the book again; nothing has to be read or translated again.

## 0.133 — A plus sign on added pages

- An **added page** has a plus sign after its page number (*208+*), so that it is not taken for the printed page with the same number. The empty page of an added spread has it, too.
- Render the book again; nothing has to be read or translated again.

## 0.132 — How a full page is fitted

- **New area *Fitting* in the settings**, with a choice for text that is too long for its page: *closer letters or smaller type* (as before, and still the default), *closer letters only*, *smaller type only*, or *neither*.
- **Neither** gives the whole book one size and one letter-spacing. Text that does not fit goes on on the next page, with the sub-headings on its way, and at the end of the chapter it gets an added page. The text always stays in reading order: from a left page it goes on on the right one, even when a heading stands at its top.
- *Closer letters only* may bring the letters closer than before, as the size never changes.
- The setting *Added pages* has moved from *Page and PDF* to *Fitting*. *Fit size and letter-spacing page by page* is gone; a book that had it switched off now has *smaller type only*, which does the same.
- Captions, footnotes and headings are fitted as before.
- Render the book again after changing it; nothing has to be read or translated again.

## 0.131 — Footnotes at one edge, page numbers without a patch

- **Footnotes start at one left edge**, that of the text above them. The first line of a printed note is indented, so a note of one line stood further in than a longer one, and one that reached the right edge of the column was even set to the right.
- **No darker patch behind some page numbers**: a number that the OCR had read as text was put on the page with its piece of scanned paper. Only its ink is drawn now, as for the other page numbers; the same goes for every other piece of the original that is kept (a note or a heading without a translation). A number whose box was too low is no longer cut in half.
- Render the book again; nothing has to be read or translated again.

## 0.130 — Footnotes and their numbers

- The **raised numbers of footnotes** are read from the page images by a small reader of their own. The OCR turned them into odd signs (`Idzikowski"` for *Idzikowski¹⁶*), and the translation then had a wrong number or none.
- **Notes and their numbers in the text are matched over the whole book**, whether it counts on through a chapter or starts again on every page. A digit that is hard to read is settled by the notes before and after it. A book without numbered notes stays as it is.
- **Every note is a text of its own**: also one that ran on inside the note above it, or was taken for ordinary text. A note that goes on at the foot of the next page is translated as one text.
- **The translation must keep the numbers.** An answer with a missing or a wrong number is asked for again.
- **What stays unclear is shown**: the page list of the render window has *note* for a note without its number in the text, or a number without its note. Put the number in by hand (¹ ² ³ …) and the entry goes away.
- "(il. 29)" in the text is no longer taken for the number of a footnote.
- *Run pipeline* with *Keep finished spreads* is enough: no scan is read again. The OCR correction looks up all words once more, which takes a few minutes, for a long book perhaps a quarter of an hour. Then translate (only the texts that changed) and render. Your corrections stay; one that only put a number right is done now by itself.

## 0.129 — The dark edge of the scan

- The **dark background of the scanner beside the paper** could be read as a scrap of text ("227" at the foot of an empty page). As it could not be translated, the page showed it as a dark strip, a piece of the original. Such a strip near an edge of the page is not drawn any more, and the centred layout does not place the page by it. Render the book again; nothing has to be read again.

## 0.128 — Short words marked by hand

- A **text area marked by hand** is always set in the translation, however short it is. A word of up to three letters ("von" alone on a line of a title page) was taken for a stray mark of the scan: it was read and translated, but the page kept the printed German word. Render the book again; nothing has to be read again.

## 0.127 — Captions that were missed

- A **caption of four lines or more on a page of pictures** was set as running text: the text of the page before flowed into its place and pushed it to the next page. A text that begins like a caption (*Abb. 25*, *52 LEOBSCHÜTZ*), or is smaller than the text of the book, stays a caption. Render the book again; nothing has to be read again.
- **A second look**: under a picture without a caption the program reads the foot of the picture again. It finds captions that were part of a drawing's frame, that no reading made sense of, or that were taken for a heading.
- **Picture numbers** are checked over the whole book. One that is out of order where exactly one is missing was misread and is put right (65 between 62 and 64 is 63) by the OCR correction, like its other changes.
- **What is still missing is shown**: the page list of the render window has *caption* for a picture without a caption, a caption without its number, or a number found nowhere. The *Page* tab says what it is; a click selects the picture.
- *Run pipeline* offers the scans with such a picture under *Redo changed pages*, once. Other scans keep their reading.

## 0.126 — Text printed sideways

- Captions that **run up or down the page**, beside a picture printed sideways, are found, read, translated and set in Polish in the same direction and place. So are turned legends in columns, one entry a line. Until now they were left out or stayed German as part of the picture.
- Turned lettering **inside** a drawing stays with the drawing. Mark it as a text area to have it translated.
- *Scan settings*: a text area has its direction beside its type: *runs: auto*, *across*, *up*, *down*. *Read now* says how it was read.
- The render window treats a turned text like any other block: text, size, font, frame and *Move*. Its width is the length of its lines. An illustration turned into text is read turned, too, when it is high and narrow.
- *Captions* in the OCR correction shows a turned caption level and reads it that way.
- The numbers of the pictures on a page without text are no longer taken for its text column.
- A list under a title keeps one entry a line, and a number in brackets at the end of an entry is not taken for the mark of another.
- Only a new reading brings the turned texts: *Redo* the scans that have them. Other scans keep their reading and are not listed as outdated.

## 0.125 — Panels that stayed empty

- *Settings*: the right side **stayed empty** after a click in the list until the mouse went over it. The *Block* tab of the render window lost its labels and buttons in the same way. Tk on the Mac does not draw what was hidden and is shown again; every widget of the program draws itself now when it comes to be shown.
- *Render › Page*: what the **whole book** is set with (fonts, ink, text size) is a small table instead of a wrapped line.

## 0.124 — Pages of pictures in the centred layout

- *Page position: centered*: pages with pictures and hardly any text were **pushed off the sheet**. A page number read as text was taken for the text column, and the page was centred by it. A column counts now only when it is a good part of the content's width, and nothing that is drawn on a page is moved over its edge.
- Pages with too few lines to measure came out some **10 % larger than the rest of the book**, with wider margins and larger pictures, in both page positions. They get the scale of the other pages now. Nothing has to be read again: render the book once more. Blocks moved by hand on such a page keep their distance in pixels, so they can be a little off.

## 0.123 — One window for all settings

- **Project › Settings…** (Cmd+comma) has every setting of the book in one place: a list of areas at the left (*Project, Reading, OCR correction, Translation, Prompt, Fonts, Text, Page and PDF, Program*), the settings of the chosen one at the right. Each area says what a change costs: only new pages, a new translation, or reading the scans again.
- *Page position*, *Added pages* and *Background* are choices in words instead of short lists.
- The window can stay open beside the render window: *Apply* and a newly chosen font show at once.
- Areas with changes that are not saved yet have a dot. Closing the window asks about them, and so does a run that would use them. With a wrong value nothing is saved, and the window goes to its area.
- *Run pipeline*, *Apply to text*, *Run translation* and *Render book…* show the settings in one line with a *Settings…* button; only what is meant for the one run is still chosen there. The **Book tab** of the render window is gone; the fonts in use, the ink and the blocks corrected by hand are at the foot of the *Page* tab.
- *Program* has the central glossary folder and the question about scans that can be read better, so that *Don't ask again* can be taken back.

## 0.122 — Hidden lists in the Book tab

- *Render › Book*: the lists for **Page position** and **Added pages** are back. In a narrow panel the hint beside them took all the room and the lists had no width at all, so only the hints were left.

## 0.121 — Pages of photographs

- Two pictures with a caption each and no other text on the page: the captions were read as **one paragraph** across the picture between them, which went on to a later page. Lines right under a picture that begin *Abb. 16* are now captions whatever their size, and no paragraph runs across a picture.
- The **cover board and the stack of page edges** beside a page are recognised on pages with large dark pictures, too. They were taken for a tall picture and pasted over the page, with strips of the photographs in it.
- A **photograph keeps its pale sky.** Where the sky is nearly as light as the paper the picture was cut off below it, and the rest stayed an empty area.
- Specks of dust between two pictures are not read as captions.
- Only a new reading brings these: *Redo* the scans that show such faults. Other scans keep their reading, so they are not listed as outdated.

## 0.120 — Text on pictures

- Text marked on a picture **never joins the running text**, whatever type it was given. A caption on a map that ended without a full stop was glued to the first paragraph of the next page. That paragraph now follows the text before the picture page, and the caption is a text of its own. The same goes for an area marked as a caption that is as long and as large as body text.
- Such a caption is flush on the side where the printed one is; it was set flush right on the left half of a picture.
- The place of the printed text in the picture is filled in the shade of the paper around it, without a visible patch.
- The step buttons of the main window lose their highlight when the pointer leaves them (an error in the log every time).

## 0.119 — Widely spaced lines

- A line printed with its **letters far apart** (*V e r l a g  f ü r  K u n s t w i s s e n s c h a f t* on a title page) is read as one line of text. The letters were taken for specks or read as nonsense, even in an area marked as text. Such lines are found without marking, too, when they stand alone on clean paper and the usual reading fails.
- In the new edition such a line keeps its spacing, at **half of the printed space**, which reads better, and closer still where the translation is longer. *Block* tab, *Letter spacing* sets another value, now up to 1 em.
- *Format text block* has a new button **Wide** (`<sp2>`), with more space between the letters than *Spaced* (`<sp>`) and wider word spaces, for any text.
- A marked area no longer leaves a patch of another shade behind on a page that gets darker to one side. The edge of the patch was found as a text of its own and came out as a piece of the scan over the line.
- Scans with such lines have to be read again (*Redo*); nothing else changes in finished books, so they are not listed as outdated.

## 0.118 — Large first letters, the render window as you left it

- A **large first letter** at the start of a chapter is recognised, one that reaches down beside two or more lines as well as one that rises above its line. Such letters used to spoil what stands beside them: *DIESES* was read as *Din*, lines changed places, and a Fraktur *U* was taken for a picture together with the whole line it begins. The letter is now read alone and put back in front of its word.
- The translation of such a paragraph begins with a large letter, too: as high as printed, or beside as many lines, with the rest of the first word in capitals where the original has it.
- *Block* tab, *First line*: `letter raised`, `letter 2 lines` to `letter 4 lines` give any paragraph of body text a large first letter; `flush` or `indent` take it away.
- Only a new reading finds the letters: *Redo* the scans on which chapters begin that way. Nothing else changes in finished books, so they are not listed as outdated. An area marked by hand over such a line has to be deleted first, because a marked area is always a text of its own.
- The **render window opens as you left it**, for every project: page, view, zoom and place on the page, tab, *blocks* and *checks*, sizes of the window and its parts. Select another page in the main window first and it opens there.
- *Run pipeline* says why finished scans can be read better: read by an older version of BookTrans, or read before the better Fraktur data (0.114) were installed. It called both an older version.

## 0.117 — Redo changed pages

- *Run pipeline* has a new choice, **Redo changed pages**, with the list already filled in: the scans read by an older version of BookTrans and those whose scan settings changed since they were read. Scans left out of the book are not in it. The list is found again after every run.
- The question about scans read by an older version has a **Don't ask again** button. It holds for all projects; the run window still lists these scans and offers to redo them. *Redo them* in the question now selects the new choice.
- The list and the orange text in the run windows can be selected and copied, and the text names all scans instead of the first six.

## 0.116 — Text blocks placed anew, added pages

- The running text is placed by one new step instead of several that got in each other's way. Paragraphs and headings follow each other at the distance they were printed with; the lines go round pictures, captions and notes. No more empty lines in the middle of a paragraph, and smaller type has closer lines. A signature or date that stands apart at the foot of a page stays there, and texts printed side by side on one line (*place, date* and *name*) stay on one line.
- The last line or two of a paragraph no longer go to the next page alone. The page is made a little closer or longer, where the sheet is free, or set slightly smaller; what still has to go on is at least three lines.
- **Added pages:** text that has no place on its page and may not go on on the next one, because a chapter or a picture page follows, gets a page of its own in the same paper, margins and type, with the **same page number**. A book of spreads gets a whole spread with the text on its left page, a book of single pages one page. *Render › Book › Added pages*: `book` (this), `page` (always one page), `none` (as before, below the text). The render window shows an added page beside the one its text comes from; the PDF has it in its place.
- Footnotes stay with their paragraph: a page is not set so that the mark of a note goes to the next page and the note stays, and a note goes to the added page with its mark. All footnotes of a book have one size; the line above them moves with them.
- A line or two under a picture on a page without other text, and lines that begin *Abb. 12*, are set as captions even when they were read as paragraphs: they stay under their picture.
- *Block* tab: one frame around the selected block instead of two. When a size or height cannot be had, the note says what is in the way and how far below it stands.
- *Move* tab: when a picture or caption was moved, the text goes round its new place a moment later, as it will in the finished book.
- When a page is read again, sizes, moves and page settings follow their block if its text and place are nearly the same, instead of being dropped (for settings saved from now on). A dated copy of the file is kept.
- When spreads are read again and the texts are numbered anew, every translation goes to the text it was made for. Texts without a translation of their own show the original, and the status line says how many.
- Nothing has to be read or translated again: *Render* is enough.

## 0.115 — Space above footnotes

- Between the last text of a page and the footnotes under it there is now at least half a line more than between two lines of the text, in every book. Notes that stood closer move down as far as the sheet is free, up to the page number; on a page that is completely full the space stays smaller, and no text is pushed to the next page. Notes you moved by hand stay where you put them.
- Footnotes printed only a little smaller than the text were often taken for paragraphs: they ran on directly under the text, in its size (Helmigk, page 20 L). They are now recognised by their mark (*1)*, *\**), the space above and the closer lines, and stand at the foot of the page in their own size. This works in books already read, with no new reading or translation.
- Not without a new reading: notes that were joined with the paragraph above into one block. *Redo* the spreads concerned; stage 2 now keeps such notes apart.

## 0.114 — Fraktur ligatures

- Books in Fraktur are read much better: the words with OCR data trained on German Fraktur prints (Mannheim University Library), which know the ligatures *tz*, *ch* and *ck*, and the numbers with the data used so far, because the new ones often take a 3 for a 5. On 68 paragraphs corrected by hand the misread words fell from 5.6 to 1.6 %, the misread numbers from 16 to 11 of 116. The new data have to be downloaded once (5 MB): `cd src/booktrans && python typeface.py fetch`; *Check environment* says when they are missing. *Run pipeline* then offers to read the finished scans of a Fraktur book again.
- OCR correction of Fraktur books: an unknown word is checked for misread ligatures and look-alike letters (*Schuß* → *Schutz*, *Stüke* → *Stücke*, *nah* → *nach*, *Entde>ung* → *Entdeckung*). When that gives a word, it is corrected and marked amber until you confirm it (*Mark as correct*) or change it; when it gives several, they are offered. Known words that are likely such a slip (*Friß* for *Fritz*) are marked amber with the suggestion. In the texts read before, this corrects 183 misread words of the sample instead of 45, without reading anything again.

## 0.113 — A page in one request

- *Run translation* with Claude sends the texts of a page together instead of one request for each paragraph, so the long instructions go once a page. On seven sample pages this took between 15 and 45 % of the tokens, and less time, and names were more consistent within a page. Every text is still checked and kept on its own: only one with a problem is asked again, a changed paragraph goes without the others (the finished texts of its page are shown to Claude for their wording), and an answer that is not exactly the list asked for is dropped and its texts are sent one by one. Local models get one text at a time as before (`--per-request`).
- Glossary: new field *Only when it means* for a German word that also means something else. Claude is told the meaning, and a translation without the Polish word is not sent again. *Gewände* (węgar, the side of a door) has it from the start: robes, and words like *umgewandelt*, were taken for it, asked three times and marked with a false warning.
- Finished translations stay valid, also those of words that get a meaning. False warnings disappear with the next *Run translation*.

## 0.112 — Headings stay in their place

- A line alone in the middle of the column with letters clearly larger than the text (1.4 × or more) is set as a heading: in its printed size, at its printed place, bold. Until now only headings printed in capitals were known; the others were set as small running text (*B. Arten des Wintersports.*, Winterführer page 16). Nothing has to be read or translated again.
- A paragraph marked H1 to H8 from end to end is a heading too. It stays where it was printed, takes the width of the column and, when it needs more height, moves the text below down. Until now it took two or more lines of the running text and slid down into the next block, leaving its own place empty.

## 0.111 — Blocks get more room

- *Block* tab: *Block height ×* now resizes the area of the block: 2 is room for twice as many lines as printed, at the usual spacing (in 0.110 it only spread the lines). The text and headings below move down into the free part of the sheet, up to the next picture or footnote; when that stops the block, the tab says so. A paragraph that runs over two pages puts more of its lines on the page of the enlarged block.
- A picture moved out of the way in the *Move* tab leaves its place to the block.
- The area of a block with a size of its own is outlined (dashed) on the rebuilt page. *Block width ×* stays on the sheet. The fields are now called *Font size*, *Block width* and *Block height*.

## 0.110 — Block settings for running text

- *Block* tab: size, letter-spacing, word space, width and alignment now work for paragraphs of running text too; until now the fields were greyed out there. A paragraph with one of them gets a frame of its own at its place in the text: the text around it keeps its size and closes up to it, all of the paragraph stays together, and at the foot of a page it may use the free room below instead of running on to the next page. *Clear* puts it back into the flow. A paragraph that crosses pages in the original still does.
- New field *Height ×* (0.2 to 5) for every text block: the lines are spread over that height, or stand closer. *Width ×* (until now *Max width ×*) takes 0.2 to 3.

## 0.109 — First lines as printed

- In a book with indented paragraphs, a paragraph of running text that has no indent in the original gets none: its first line starts near the edge of the column and not right of the lines below it (lists, the rest of a paragraph at the top of a page). Until now every paragraph got the book's indent; a paragraph of a single line still does, as one line does not tell. A number typed in *Paragraph indent* (*Book* tab) still goes for all.
- *Block* tab: *First line* sets one paragraph of body text by hand, *indent* or *flush*; blank is as printed.

## 0.108 — Besley Condensed Bold

- New bundled font: Besley Condensed Bold (SIL Open Font License), a narrow, heavy slab serif in the manner of the condensed *Egyptienne* of guidebook headings around 1900. It is in the lists for the bold font and the alternative fonts.

## 0.107 — Paragraphs move one by one

- *Move* tab: every paragraph and heading of running text can be selected and moved by itself, like any other block; until now the running text of a page was one piece. *Whole page*, *All above* / *All below* or a frame take several together. When the book is laid out again and lines of a paragraph land on the next page, only those on its own page are moved.
- The end of a paragraph that began on the page before has no block on this page; it is selected as *text from the page before*.
- The checks report a paragraph that was moved over its neighbour.

## 0.106 — A click selects the text you see

- *Block* tab: a click on the rebuilt page selects the block whose translation is drawn there. Until now it went by the place of the blocks in the original, so where running text had shifted a click selected the neighbour, or nothing (*Strona* and the heading below it on the Winterführer's page V). Beside the text, and on the original, the place in the original still counts.
- *Move* tab: the direction buttons stand in a cross, with *Reset* (until now *Back to original place*) in the middle and *Undo* below.

## 0.105 — Direction buttons in the Move tab

- The *Move* tab has one field for the pixels and four buttons, *Left*, *Right*, *Up* and *Down*, instead of the fields *right* and *down*, where left and up needed a minus sign. Pressing a button again moves the selection by the same distance again.

## 0.104 — Moving blocks

- The render window has a *Move* tab: blocks and illustrations of a page can be given another place, one or several together. Click or draw a frame to select (Shift adds), *All above* / *All below* extend the selection, then drag, use the arrow keys (1 px, with Shift 10) or type the pixels. *Undo* takes moves back, *Back to original place* resets them. Moves are saved with the other adjustments, count for the collision checks and for the final render and the PDF, and show at once: the book is not laid out again.
- The dots and the page number of a contents entry go with it. The running text of a page moves as one piece.
- A contents entry that needs a second line has it one row below the first; it stood almost two rows below, on another entry. Its page number stands beside the last line. Such an entry no longer counts as an overflow, only as a collision when it runs into another one.
- *Clear* in the *Block* tab leaves the place of the block alone.

## 0.103 — Marked entries at the edge of a contents page

- A table of contents: a line marked by hand is read whole also where it reaches into the edge of the page that is otherwise ignored (the last line of the Winterführer's page IV lost its lower half and came out as a scrap), and so are its dots and its page number beside the marking.

## 0.102 — An interrupted translation

- *Start all stages* and the *Translate* window say before the run how many texts will be sent to the model and why: another prompt or model, new or changed German, an earlier run that did not get to the end. They ask when the prompt or the model changed, or when more than 20 texts of a translated book are to be sent. Until now only the texts still in the output counted, so the rest of an interrupted run came as a surprise.
- A run that is stopped no longer leaves the rest of the book without a translation: texts that wait for a new answer keep their earlier translation, from the last output or from the answer cache, and everything that is ready is written first.
- The log says at the start how many texts go to the model, how many are ready, and the reasons.
- The main window counts such texts as still to do. The output and the answer cache are written in one step, so stopping a run cannot leave half a file.

## 0.101 — Three alternative fonts

- A book can have three alternative fonts for marked words instead of one: *Alt font 1* (until now *Font B*, `<f2>`; marked texts and its setting stay as they are), *Alt font 2* (`<f3>`) and *Alt font 3* (`<f4>`). They are chosen in the *Book* tab from the same list, or from a file with *…*. Left blank they are Archivo Narrow Bold, Libre Bodoni Bold and Rum Raisin. `render.py` and `booktrans.py` have `--f3-font` and `--f4-font`.
- *Format text block…* has a row *Font*: *Default font*, *Alt font 1*, *Alt font 2*, *Alt font 3*. Another font replaces the one a selection has. *Default font* takes the alternative font off and leaves bold, heading size and the rest; it also works on a few words in the middle of a longer marking.
- In the *Book* tab *Font* is now called *Default font*, and the choice auto / antiqua / fraktur above it *Font set*. Short fields stand side by side, so the tab is no taller than before.

## 0.100 — Every typed space and new line counts

- Several spaces in a row, and spaces at the start of a line, now show on the page in a text corrected by hand. Until now they were drawn as one, or not at all. Each extra space has the width of an ordinary word space and is not stretched in a justified line; at the end of a line they take no room. A machine translation is laid out as before.
- Empty lines typed in a text corrected by hand make empty lines on the page: before the text, inside it and after it. Until now the window removed those around the text when it saved, and the layout dropped those inside it (so since 0.55). An empty line is one line of the text's own size, also in a heading.
- A new line in a heading outside the text flow gives the heading one more line and lets the text below start lower; before, the type was made smaller and the line was reported as overflow. On a title page such a text takes the free room around it, as with H1 to H8.
- Empty lines at the end of a text do nothing in captions, footnotes, contents entries and on title pages, nor at the foot of a page.
- Marking a whole line (Bold, H3 …) no longer takes its line end into the marking. Such a line end in older corrections still does nothing, so finished pages stay as they were.
- *Format text block…* keeps spaces typed before the first word.

## 0.99 — Rum Raisin

- New bundled font: Rum Raisin (SIL Open Font License), narrow, dark and rounded, for titles in the manner of the Secession. One weight, no italic.
- Raised note digits inside *Font B* words are set from ordinary digits when Font B lacks them, instead of as empty boxes.

## 0.98 — A library of period fonts

- New bundled fonts, all with the Polish letters (SIL Open Font License): Old Standard, Libre Bodoni, Besley, Archivo Narrow and Abril Fatface.
- The font fields of the *Book* tab have a list of the bundled fonts; one chosen there is used at once. *…* still takes any font file. In
  `project.json` and for `render.py --font` a bundled font can be given by its name, e.g. `Old Standard`.
- *Font B* is Archivo Narrow Bold unless the book has another one, so the button works at once (before: the ordinary font). Words already marked
  *Font B* in a book without one change with it.

## 0.97 — Font B says when it has no font

- A font chosen with *…* in the *Book* tab is used at once, together with the other values in the tab; before, it did nothing until *Apply*.
  A path typed into the field still waits for *Apply*.
- Marking words as *Font B* while the book has no Font B says so and where to choose one. Such words are set in the ordinary font.

## 0.96 — Start all stages

- ***Start all stages*** in the *Run pipeline* window runs the pipeline with its OCR correction and then the translation, without waiting for you in
  between. It processes what is chosen in the window; with *Keep finished spreads* only new or changed scans are read, and only
  new or changed texts are translated.
- Everything there is to ask is asked before the first stage starts. When a stage fails or is stopped, the next ones do not start; the status
  names the stage.
- When the pipeline had to skip the OCR correction (dictionaries missing), the run stops before the translation instead of translating the
  corrected text of an earlier run.
- Corrections saved while the pipeline is running are taken into the text before it is translated.
- Fixed: the render window could stay at "laying out the book…" when a page was turned or zoomed at the moment a layout was finished.

## 0.95 — a window for the text of a block

- ***Format text block…*** in the *Block* tab of the render window opens the translation in its own window, with the marking buttons, the heading
  sizes, *Save text*, *Machine translation* and the German original. In the tab the buttons had left no room for the text. The button is
  active when a text block is selected; the window can stay open and shows the block selected on the page.
- A changed text that is not saved is asked about before another block or page is shown, and before a window closes. Before, it was lost.
- *Cmd/Ctrl+S* or *Cmd/Ctrl+Enter* saves the text, *Esc* closes the window.
- A project in a folder for temporary files (a test, a trial script) no longer goes into the list of recent projects. A few of them could push
  the real ones out of it.

## 0.94 — title pages keep their lines, H1 to H8, centred text

- **Fixed: lines of a title page landed on a later page.** Lines marked as text areas on a title page without a type were set as running text: all in one
  small size, and those that did not fit went on to the next page with text. Now each stays in its place, centred, at the size it
  was printed. The same goes for title pages the program reads by itself, and for areas marked on any page without running text. Nothing has
  to be processed again: open the render window or render the book.
- **Heading sizes H1 to H8** (*Render > Block*), from 4 × the text size to 0.9 ×; H1 was 2 ×. The old H1 to H4 are now H4 to H7: texts already marked are
  renumbered and keep their size, and so do sizes set in a project (*Book* tab, *H1 … H8 ×*, 0.5 to 8).
- On a title page an enlarged line takes the free room around it, and is made no larger than that room holds.
- **Centre** (`<c>`) sets the marked words centred on their own lines, also inside running text.
- The marking buttons of the *Block* tab stand in rows; the last ones were cut off unless the panel was made wider.
- *Centre* and the heading sizes go for the whole text when nothing is selected; another size replaces the one that is there.

## 0.93 — page types in Scan settings, better contents pages

- **Page type** in *Scan settings*, for each page: *automatic* (as before), *text* or *contents*. The pipeline follows it on the next run, also where it
  would not have recognised a table of contents by itself, or took a page for one that is not. It can be set for several scans at once.
- **What can be marked follows the page type.** On a *contents* page a text area is an *entry* or a *heading*: what is in it stays together and gets
  the page number on its line. Only entries that are divided wrongly need one. Other pages offer the types they had.
- ***Claude Help!*** fills in the page type; one set by hand stays. An index is named as such, but still read as ordinary text.
- Contents pages are divided better: page numbers that are faint or stand beside the column are no longer lost or taken for text; a description under an entry is
  one block instead of a heading and pieces; an entry is not joined to a line further down across another one; ditto marks („) are kept and no longer
  shift a line or shrink it; a line the OCR gives nothing for is tried again with more paper around it.
- Contents pages that are already processed change when they are read again: set their page type, or choose *redo* for them.
- Fixed: an error message in the terminal when *Scan settings* opened (0.92).

## 0.92 — Claude Help! in sight

- The *Claude Help!* button of *Scan settings* was outside the window unless that was made wider. It is now at the top right, and all
  buttons of the window are in sight down to its smallest size (now 1085 px wide on macOS; the zoom buttons were cut off below that).

## 0.91 — Claude Help! in Scan settings

- **Claude Help!** in *Scan settings* suggests the layout of the scan shown: text areas with their type, pictures and drawings, and small ornaments
  (vignettes, decorated rules). They appear as marked areas to check and change; nothing is stored before *OK*, and *Undo* takes all of
  it back. The scan is sent to Claude through Claude Code only when the button is pressed; a page takes about 5 seconds.
- The page is **straightened first**: a tilt of 0.5° or more goes into the *Straighten* field, also for a title page with a few lines, which the
  pipeline cannot measure. This is measured on your computer. A value that is already there stays.
- The rectangles are drawn to the print. On a table of contents or an index only pictures are marked: the program reads its entries one by one,
  which text areas would prevent. Areas that are already there are replaced only after a question.
- The text still comes from the OCR; *Claude Help!* in the OCR correction corrects it, as before.

## 0.90 — no scan settings lost by closing the window

- *Scan settings* asks when it is closed with changes that are not saved (*Cancel*, Esc, the close button, opening another project, quitting):
  save them, discard them, or go back. Before, marked areas and other settings were lost without a word unless *OK* was pressed.
- *Run pipeline* asks when that window is open with changes that are not saved: save them and run, run without them, or do not start.

## 0.89 — text on a drawing

- A text area marked in *Scan settings* may lie on a picture, found or marked. The text in it is read, translated and set like any other, and
  that rectangle is blanked in the picture; the rest of the drawing stays. Before, the picture was cut down to one smaller rectangle, and a
  text area drawn over a marked picture area replaced it. Areas of the same kind still replace each other.
- Draw the rectangle close around the letters: a line of the drawing inside it goes too. On a photograph a paper-coloured box would show.
- The type chosen for a marked area is kept: a caption of four lines or more is no longer set as body text. Lines beside a marked
  caption are judged as if the program had found it.
- A marked list (*a, b, c …* or *1, 2, 3 …*, one entry a line) keeps its lines in the translation, with the marks as printed.

## 0.88 — the facts of the project in a bar with fields

- The line with folder, sizes and counts in the main window is now a lighter bar across the window with one value per field: scans folder,
  TIFF files, their size, project data, text, translated, flagged. It no longer wraps: a long folder is shortened in the
  middle, and a click on it opens the folder.

## 0.87 — a translation prompt for each book

- *Project › Translation prompt…* (also *Edit…* in the translation window) shows the prompt and the rules that go in front of every
  translation request, and lets you change them for this book only: its region or subject, say. They are kept in the project
  (`prompts/`); *Back to the default text* returns to BookTrans's own.
- A changed prompt means that the whole book is translated again. The step row says *prompt changed*, and the translation window says how many
  texts that concerns and asks before it starts. A run of a few pages is a trial and does not ask. Going back to an earlier
  wording takes the answers from the cache.

## 0.86 — size of the project data, rounded step buttons

- The main window shows how much disk space the project's own data takes, beside the size of the scans: *Scans: … (107 TIFF files,
  … GB) · project data: … GB*. *Project › Clear project data…* lists the parts.
- The five step buttons have slightly rounded corners like the other buttons, and are a little lighter.

## 0.85 — the steps of a book as a row of buttons, a split title line with adjustments

The main window shows the work as five equal buttons joined by arrows: *1 Run pipeline → 2 Correct words → 3 Apply to text →
4 Translate → 5 Render*. Under each stands its state: finished, what is new since, or which step has to come first; the next step has a
blue frame. So after a change you see what to run again. All buttons can still be pressed at any time.

- *Correct words* is new here: it opens the selected page, or the first one with uncertain words.
- *Apply to text* is the former *Re-run OCR correction*, also in the Project menu (same shortcut).
- `render.py` notes its options in `report.json`, so that changed render settings are noticed (for books rendered from now on).

Rendering:

- A line of a title page read in several pieces stays one line when one of the pieces has an adjustment by hand. Before, any
  adjustment switched this off and the pieces could run into each other. The size set by hand still counts.
- An adjustment made for an older text of a block is no longer brought back when you change something else on that block, and is not
  shown as if it were in effect.

## 0.84 — title pages and contents after a new reading of the scans, straightening by hand as a starting point

Scans read again (*Straighten*, say) can come out as slightly different blocks. The rendering now copes with that:

- A line in capitals alone on its page is set as a title (capitals, on its own centre), also when it was read as a paragraph. A dark
  scan edge read as a row of one character (*22222*) is left out.
- Lines of a title page printed around one centre stay centred, whatever the length of the translation.
- A line of a title page read in several pieces is set as one line when the translated pieces would run into each other.
- A contents entry that needs more lines than printed sets them closer together instead of running into the next entry.
- A Polish text corrected by hand is kept when a new reading changes only a letter or two of its German. Corrections saved before
  this version get this too, from the next time any correction is saved in the render window; one that has already lost its block stays listed under the *Show…* button
  of the render window.

*Straighten* in the scan settings is now where the pipeline starts, not the last word: it turns the page by your value, measures what is
left on the lines of text and corrects that too (up to 1.5°; a larger difference means one of the two is wrong, and yours counts).
A page with fewer than six long lines, or one kept as a picture, gets your value alone; 0 still leaves the page as it is. This holds for
scans read from now on: finished scans are not read again for it.

## 0.83 — the render window lays out faster and shows that it works

- The stopwatch on the app icon also appears while a window works by itself for more than about a second: opening the render window,
  laying out the book after a change, drawing a page.
- The layout of a long book is faster, above all after a change in the render window: a paragraph already broken into lines with the
  same text, size and line widths is not worked out again. Nothing is skipped: the plan is the same, line by line.

## 0.82 — half the disk space for a book

- Each page image was stored twice, in `stages/` and in `pages/`. Both names now stand for one file (a hard link); on a disk that
  cannot do this, it is copied as before. A book of 107 scans needs about 7 GB less. The next *Run pipeline* does it for an existing book too.
- The pictures of what each stage found (`debug/`, about 25 MB per scan) are written only with `booktrans.py --debug-images`. The
  program never reads them; those of earlier runs can be deleted.
- Images in `pages/` that no page of the book uses any more are removed.

## 0.81 — the last words of a justified line are not a drawing

- A word cut off from its line by a wide word space (*gehören,¹³  sowie*) was too short to count as text. Together with a footnote
  rule below it, or with words of the next lines, it could pass as a small drawing, which covered the text and cut the paragraph.
  Such words now count as text when a drawing is judged. This only removes false drawings, it never adds one.
- *Run pipeline* says that finished scans were read by an older version. Only scans with such a false drawing change: redo those.

## 0.80 — progress of the OCR correction, a stopwatch on the icon

- The OCR correction writes a line every 10 seconds: *unit 350 of 777 (44%), 1200 new words looked up*. It was silent until the end.
- While something is running (pipeline, OCR correction, translation, rendering, *Claude Help!*) the app icon in the Dock has a
  stopwatch. It goes when the last job has ended, also when it was stopped or failed.

## 0.79 — the OCR correction remembers the words it has looked up

- Looking up unknown words is nearly all the time of the OCR correction. The results are now kept in `ocr_words.json` beside the
  document, so the next run looks up only words that are new: after a few scans were read again, or for *Re-run OCR correction*.
- The result is the same as without: names, your decisions and everything that depends on the text around a word are worked out
  afresh in every run. New dictionaries, glossary files, options or a new version of the program start a new list.
- A stopped run keeps the words it has looked up so far.

## 0.78 — paging through the scans, no old pages in the render folder

- *Scan settings* has **◀ Prev** and **Next ▶** (also PageUp / PageDown) and shows *scan 3 of 108*. Zoom and marking tool stay, and the
  next scan is loaded ahead.
- **A render removes the page images that are no page of the book any more.** When a scan became a single page or was left out, the
  later pages got other numbers and sides, and the old files stayed among the new ones. There is no need to empty the `render` folder
  by hand. `book.pdf` and files with other names are never removed.

## 0.77 — text and picture areas marked by hand

- **Mark text area** and **Mark picture area** in *Scan settings*: draw a rectangle where the program misses a subtitle, reads it only
  in part, or takes text for a picture. Any number of areas; a new one replaces those it crosses, *Undo* brings them back.
  - A text area is read alone and becomes exactly one block; mark every paragraph separately. Its type (heading, caption, paragraph,
    footnote) is decided by the program or chosen.
  - A picture area becomes one picture, exactly as drawn; nothing in it is read.
  - The rest of the page is found automatically as before.
- **Read now** shows what the OCR reads in the selected text area, without running the pipeline.
- The preview can be enlarged up to 400 %, and shows what the program found on a finished scan as thin dashed outlines.
- The next run reads the scans with new areas again, and only those (`areas.py`, `stage1.py --areas`).

## 0.76 — OCR correction keeps names

- **A capitalised word is changed only when something speaks for the replacement**; otherwise it stays as printed and is flagged
  (`name_risk`). Before, a one-letter difference from a dictionary word was enough: *Peter Parler* became *Parser*, *HADELT* became
  *HANDELT*, and the wrong name went into the translation unseen. Words in capitals had no protection at all.
  - Kept, as *watch*: a word next to an initial, first name, title or *Kreis* (`glossary/first_names.txt`), a word the book prints
    again and again, and its compounds (*Hofbaude* in a book full of *Bauden*).
  - Kept, as *uncertain*: a word with no evidence either way. There are more words to check than before.
  - Still corrected: typical OCR slips (*SUDPORTAL* → *SÜDPORTAL*) and misreadings of a word the book uses often (*Proyinz* → *Provinz*).
- Names and compounds are no longer split (*Rathmannsdorf* → *Rath manns dorf*); a lost space before or after a small word still is found.
- Words in capitals are known with SS for ß (*GROSSES*, *STRASSEN*), and so are glossary names with an ending (*Neisser*, *Kreuzburger*).
- To repair a finished book, run *Re-run OCR correction*, then the translation. `--aggressive` still changes names.

## 0.75 — settings of single scans

- **Scan settings**: one project can mix spreads and single pages, and single scans can be treated differently. Before the first run the
  main window lists the scans, and a double click opens their settings; later they are in the right-click menu of the page list,
  *Page › Settings of its scan…* and *Project › Scan settings…*. Several scans can be set at once.
  - *Page layout*: as the project, spread, single page or crop.
  - *Keep as a picture*: nothing is read or translated, and the rebuilt page is the scan itself, untrimmed; for a spread also the left
    or the right page alone.
  - *Straighten*: the tilt in degrees, typed or measured by dragging along a line of text in the preview. The pipeline measures it
    itself, but not on a page with few lines of text.
  - *Leave this scan out of the book*: blank pages, colour charts. The other scans keep their block ids, so corrections stay.
- The next run redoes the scans whose settings changed, and only those, also with *Keep finished spreads*; the run window lists them.
- `booktrans.py --scan-settings FILE` (a `project.json`), `stage1.py --picture`, `--straighten`; `scan_settings.py`.

## 0.74 — BookTrans.app for macOS

- `python3.12 macos/make_app.py` makes **BookTrans.app** (in `~/Applications`, or `--to FOLDER`): the program with its own icon and name in
  the Finder, the Dock, Spotlight and the menu bar, instead of "Python". It runs `gui.py` of this folder with the Python the
  script was started with, so `git pull` updates the app too.
- The app finds Tesseract and `claude` without a terminal, writes messages to `~/Library/Logs/BookTrans.log`, and says in a window
  when it cannot start (the folder was moved, Python was replaced, no access to the folder).
- `assets/BookTrans.icns`, drawn by `assets/make_icon.py` in Apple's icon grid.

## 0.73 — Run pipeline asks about scans read by an older version

- When finished scans were read by an older version, *Run pipeline* now opens with a question: it says what that means for the
  correction, the translation and the rendering, and offers *Redo them* or *Cancel*. *Redo them* selects those scans and *Cancel*
  changes nothing; both go back to the run window, where *Start* begins the run. The line in the window (0.72) was easy to miss;
  it stays, for a change of mind (`gui_run.OutdatedDialog`).

## 0.72 — corrections survive a new reading of the scans

- **Corrections are carried over** (`carry.py`). An edit or a word decision was tied to the exact OCR text of its paragraph; when the
  scans were read again and the paragraph gained a word or a line, or was joined to the next one, the correction was set aside.
  Now it follows its word: old and new text are compared word by word, and a correction is placed only where the words around it are
  the same. A line added by hand that the OCR now finds itself is not added twice. Before anything moves, a dated copy of
  `unit_edits.json` and `ocr_decisions.json` is kept beside them.
- **Project › Corrections set aside…** lists those that found no certain place, with the page; a double click goes to it.
- To find the old places the GUI keeps the OCR texts in `review/ocr_texts.json`, written whenever a project is loaded. **Open a
  project once with this version before running the pipeline again.** Edits set aside before 0.72 have no old text:
  they are listed against what the passage reads now.
- **The run window says when finished scans were read by an older version** and offers to redo them. *Keep finished spreads* keeps
  their old text, so an improvement of the OCR did not reach a book already processed, without a word about it.
  (`stages/<scan>/reading.json`, `version.READING`.)
- Without OCR correction (`document.json` only), editing a paragraph twice tied the edit to the edited text, so it was lost
  on the next load. Fixed (`unit_edits.raw_text`).

## 0.71 — render fixes: captions, headings, broken sentences, note numbers

Found in the first complete render of *Deutsche Kulturdenkmäler in Oberschlesien* (214 pages).

- **Captions set far too large, over the picture and the text.** The box Tesseract gives a word right under a picture can include a
  strip of the picture: 24 px for letters of 8. The height is now checked against the width of the letters
  (`captions.credible_height`), so such a caption is no longer taken for a heading either. Caption pieces that lay over each other are
  one caption; a text line beside a picture stays in its paragraph; a long caption on a page without body text is a caption.
- **Body text on the wrong side of a heading.** The text between two headings is now a section of its own (`layout.py`,
  `_Flow._sections`): it never runs past the next heading. A heading moves up or down by whole lines when the Polish text
  above it is shorter or longer, and the last page of a chapter may use its empty lines.
- **Sentences cut in two.** Across pages a paragraph now also goes on before a capital letter, when its last line is full, the
  sentence is open, the size is the same and no heading stands between (`stage4.runs_on`). Where scans are missing (a jump in the
  file numbers) the strict rule stays.
- **Lost words.** Words with a raised note number (`Urkunden.⁶`) and dates (`1250–1350`) were dropped by the OCR without a trace, and
  often cut the paragraph there. They are kept, or their place in the line is read again (`stage2.with_doubtful_words`,
  `fill_holes`). They keep their low confidence, so the correction window marks them.
- **Empty boxes instead of ⁵ to ⁹.** Crimson Text has no such characters; raised digits the font lacks are set as small ordinary ones
  (`typeset.note_digits`).
- The headings and the note numbers are right as soon as the book is rendered again. The other three need the pages to be
  processed again (*Run pipeline*, all scans), and then the changed paragraphs translated.

## 0.70 — long footnotes under a few lines of text

- A footnote with more lines than the text above it was read as part of the paragraph, and its number was joined to the last word of
  the text (page 165 of *Deutsche Kulturdenkmäler*: `Süd-` + `1%`). The program took the size of the note for the normal text size.
  It now uses the size of the text above when the smaller lines run down to the foot of the page, stand off by a gap, and start with a
  note number or under a printed rule (`stage2.body_above_notes`).
- A page processed before must be processed again: *Run pipeline*, redo the scan.

## 0.69 — tables of contents, Fraktur, forward autocorrect

### Forward autocorrect

- *Write* on a flagged word also corrects the **later** flagged words of the book that the OCR read exactly the same (same
  case) and that nobody has decided yet. The window says how many and on which pages (`forward.py`).
- These words are flagged as `forward`, not as human corrections: **light green** on the page (words corrected by hand are now a
  darker green), with their own switch in the correction window and their own column *Forward* in the page list.
- *Mark as correct* confirms such a word (it turns dark green); a right click also offers to put the OCR word back in that one place.
  Writing another word over the first one changes the forward ones after it too; writing the OCR word takes them back.
- The flag is kept in `review/unit_edits.json` (`forward`) and survives new pipeline runs. Pages open in another window with
  unsaved changes are left alone.
- Fixed: after a run that renumbered the paragraphs, saving a paragraph could overwrite the saved edit of another one that had the
  same number before.

### Fraktur or Antiqua

The program finds out which kind of type a book is printed in, and presets the OCR data and the output font.

- **OCR language `auto`** (new default for new projects and `booktrans.py`): text areas of a few scans are read with the Antiqua
  model (`deu`) and the Fraktur model (`deu_latf`); the one that reads more letters with confidence is used for the whole book
  (`typeface.py`, 5-13 s per book). `--resume` keeps the answer. Existing projects keep their language, `deu`.
- **Fraktur data**: download once with `python typeface.py fetch` (13 MB, into `tessdata/`). If a book looks like Fraktur and they
  are missing, the run stops before anything is deleted and says so. Antiqua books do not need them.
- **Default font by typeface**: Antiqua: Crimson Text as before; Fraktur: **Grenze Gotisch** (bundled, OFL). Both are set in
  `config/fonts.json`. In the render window, *Book*, *Default font* chooses `auto`, `antiqua` or `fraktur`; a font file named
  under *Font* still wins (`render.py --font-set`).
- Text read with the Fraktur model is stored in today's letters: `ſ` as `s`, and the `<` the model writes for the ligature ch as `ch`.
- `document.json` has `typeface` and `ocr_lang`.
- Checked: all five books at hand recognised (four Antiqua, one folder of Fraktur scans); two Antiqua spreads give the same
  `document.json` as 0.68 apart from the two new fields.
- Limits: one answer for the whole book. The Fraktur model often reads tz as `ß` (`Görlißer`) and ck as `d` or `k`.

### Tables of contents

Before, a contents page went through the same steps as running text: page numbers got lost, dots were read as letters, and the
whole page could become one picture. Now such a page is recognised before OCR and read entry by entry.

- **Recognised by its column of page numbers** (`contents.py`): short items on one right-hand edge, clear of the text or led to by
  dots, on blank paper. Only then are they read; most must be numbers, and they must rise down the page. Other pages take the same
  path as before.
- **Entries**: a title of several lines is one entry, joined with its number by following the dots (curved pages too). Authors
  printed beside the titles, a line on the author's post, and large headings stay separate. Letter-spaced capitals (`I N H A L T`)
  are read as a word.
- **document.json**: page `type: contents`, blocks `contents_entry` with `page_ref` (the number) and `leader` (the dots); the
  printed numbers are kept as picture crops. An entry with a number is never dropped as noise.
- **Drawing**: the number stays where it was printed, the last line of the translation stands on its row, and a new row of dots
  runs from the end of the text to the number. Entries of one kind share one type size.
- Checked: 322 processed pages of 5 books, only contents pages recognised; 8 other spreads of the current book give the same
  `document.json` as 0.68. Contents pages of 4 books come out complete.
- Limits: the numbers are those of the original book. On the phone photos of the *Winterführer* some entries are still misread,
  and its descriptions under the entries are cut into pieces. Subject indexes are not handled yet. A page processed before
  0.69 must be processed again.

## 0.68 — Claude Help! checks the flagged words

Owner's question: can Claude clear a page of its uncertain words, when they are only names and old spellings the dictionary lacks?

- **Claude Help!** now also sends the page's open flagged words (uncertain and watch), each with the text around it. Claude writes
  each one as it is printed and says whether every letter was legible.
- A word that reads exactly the same and was legible is **confirmed**: *Save* accepts it like *Accept as it is* (stored in
  `review/ocr_decisions.json`, *Undo my decision* works). *Revert* drops the confirmations; nothing is stored before *Save*.
- A word Claude reads differently is changed in the text, as before. Illegible words, and different readings that did not get into
  the text, stay flagged; the status line names them.
- A confirmed word changed by hand before *Save* is not accepted. A word divided by a page break is not asked about.
- Checked on two pages of the current book (166 and 29 flagged words): 123 and 26 confirmed. With a letter changed in 190 of these
  words, none of the wrong spellings was confirmed. A page took 17-37 s.

## 0.67 — page size of sparse pages, scan edges

- **Pages with little text** (title, contents, plates): the line pitch cannot be measured there, and the scan was analysed at full
  size: a spread of plates became one picture, a title page kept Tesseract busy for minutes. Now the scan's DPI decides
  (`scale.dpi_scale`: DPI / 135; not below 1250 px height; without a usable DPI as before). A few widely spaced lines no longer
  set the scale either.
- **Beside the page**: cover flap, stacked pages and loose sheets on the outer side of a spread are ignored up to the page's own
  edge (`illustrations.page_edge`: a line or step over the whole height, both ends included, within 30 % of the width). Marks
  found in the ignored border are dropped. *Edge margin* set by hand still wins; single pages and crops are unchanged.
- Checked on 8 spreads of the current book: the 5 text spreads give the same blocks as before; 3 spreads of plates now have
  separate pictures and captions. `page_edge` cuts no text or picture on that book's 198 pages analysed at working size.
- Known: a loose sheet lying at an angle beside an empty page is still taken for a picture (0157).

## 0.66 — OCR correction: Claude Help!

Owner's request: for hopeless pages, let Claude read the page image and fill in the page's JSON.

- **Claude Help!** in the OCR correction window sends the page image (at most 2400 px) with the paragraphs' boxes and current
  text to Claude, through the Claude Code login that the translation uses (its model when the translation engine is
  claude-code, else opus). Nothing is sent without pressing the button. A page takes about 12 s.
- The answer goes into the review JSON as an **unsaved** change with the changed words highlighted: compare, then *Save*, or
  *Revert*. The status line lists printed text that lies in no paragraph.
- Only the text of existing paragraphs changes; boxes, roles and the division into paragraphs do not. Text without a
  paragraph is not added, and a page without paragraphs cannot be helped yet.
- A paragraph over a page break: only this page's part is sent; the word divided by the break is left alone. A paragraph edited
  while Claude reads keeps the edit. The page cannot be changed while Claude reads; closing the window drops the answer.
- `claude_page.py` (toolkit-free), `prompts/ocr_page.txt`; `translate.chat_claude_code` takes another command line (`cmd`) and
  can return the whole result (`whole`). The pipeline, translation and rendering are unchanged.
- Tests: `test_claude_page.py` (5), `test_gui_claude.py` (6).

## 0.65 — OCR correction: the total number of pages

Owner's request: the line at the top of the OCR correction window says `Page 10 of 214 (R)`, not only `Page 10 (R)`.

## 0.64 — word window: Mark as correct goes on to the next word

Owner's request: *Mark as correct* accepts the word and then does what *Next* does, onto the next page too. After the last word of
the book's flagged pages it stays on the word. *Write* still stays. Tests: 1 new (`test_gui_word.py`), 1 changed.

## 0.63 — word window: Mark as correct; Next goes on to the next page

Owner's request.

- **Mark as correct** accepts a flagged word as it is (the same decision as *Accept as it is* in the right-click menu,
  `review/ocr_decisions.json`): it turns green, the text is not touched and the window stays. Active for open flags
  (uncertain, watch) only. Key: Cmd/Ctrl+Enter.
- **Next** after the last marked word of a page goes on to the next page that has an open flag and opens its first one; pages
  without one are passed over. Classes that are switched off do not count. Unsaved typing in the review JSON is asked about
  first, as with *Next* page. A page that is open in its own window is continued there. *Previous* stays on the page.
- Tests: 5 new (`test_gui_word.py`).

## 0.62 — OCR correction: two marked words in one OCR word

Owner's report: after *Write* the word window said "decided by a human", but the highlight on the page kept its old colour.

- Cause: Tesseract reads `Boidol-Kattowit` as one word with one box, and both of its marks were drawn over the whole box; the
  open one lay on top and hid the green one. Only the upper mark could be clicked.
- A mark that covers only part of an OCR word now gets that part of the box, cut at the hyphen or other
  separator and estimated from the number of characters (`pageindex._part_box`); the whole box when only punctuation is left over.
- Takes effect at once, without a pipeline run.
- Tests: 1 new (`test_pageindex.py`).

## 0.61 — OCR correction: the word window

Owner's request: an easier way to correct the marked words than editing the review JSON.

- A click on a mark opens a small window (`gui_word.WordWindow`): the word's status in its colour (corrected
  automatically, uncertain, watch, decided by a human), the word in a text box, the candidates (for an automatic correction:
  what the OCR read), and **Previous**, **Next**, **Write**, **Close**. The click still puts the cursor on the word in the text.
- *Write* replaces the word in its text block and saves (`review/unit_edits.json`, like *Save*; other unsaved typing in the
  JSON is saved with it); the window stays on the word. An unchanged or empty box writes nothing. *Previous* / *Next* follow the
  reading order of the page and skip classes that are switched off; a typed word that was not written is dropped, with a note.
  *Close* leaves without writing. Keys: Enter = Write, Up / Down = Previous / Next, Esc = Close.
- The word is outlined on the page and scrolled into view.
- `unit_edits.word_range`: finds the word of a mark in the current text also after it was edited (word-by-word comparison), so
  an edited word can be opened and corrected again; *Find in the text* uses it too.
- An automatic correction whose word a human changed is now shown as decided (green); it stayed blue.
- Character comparisons of edited paragraphs are remembered: with 531 edited paragraphs a save re-marks the book in 0.1 s
  instead of 5.8 s.
- Tests: `test_gui_word.py` (9), 10 more in `test_unit_edits.py`.

## 0.60 — the fold of a spread: a line over the whole height, not the darkest column

Owner's report: in the full scan of *Deutsche Kulturdenkmäler in Oberschlesien* (107 scans) the spreads were cut far from
the fold; page 10 began in the middle of page 9's text.

- Cause: `detect_gutter` took the darkest column (median brightness) between 38 % and 62 % of the width. A photo taller
  than half the scan is darker than any gutter shadow and won; where the page curves into the light the fold is *brighter*
  than the paper with only a hairline shadow; and on the last scan the fold lies at 65 % of the width.
- Now: the scan is cut into 48 flat strips; each votes for the columns with a narrow dark line or a brightness step
  (votes are capped, so a strong photo edge counts no more than the fold); the column most strips agree on is the fold.
  Searched between 30 % and 70 % of the width, the centre preferred. Distances are fractions of the width, contrasts
  fractions of the paper's brightness.
- Checked by eye on the 106 spreads of the book and the 10 older sample spreads: all cut at the fold. On the older
  samples the cut moves about 1 % of the width to the left, from the darkest part of the shadow to the page edge itself.
- Takes effect when stage 1 runs again: a full run, or *Redo* of the affected spreads (`--resume` keeps the old cut).
- Not covered: a single page among spreads (the cover) is still cut in two; the layout is one setting for the whole book.
- Tests: `test_fold.py` (9).

## 0.59 — reading order: regions starting on the same line are read left to right

Owner's report: on the Winterführer's page 3 the text "Die Ausübung des Wintersports …" came before its heading
"4. Gefahren des Wintersports.". Stage 2 orders regions by top, then left edge; the region to the right of the run-in
heading wraps to the left margin on its second line, so its box starts further left (52 against 62) and it was
ordered first - unit, translation and body flow followed that order.

- `reading_order.same_line_order`: two neighbouring regions whose first lines share a text line (tops within half a
  line height), the first one wholly to the right of the other's first line, are swapped. Applied to each page's
  regions in stage 4 (before linking and building the units) and to the blocks in docmodel (`reading_order`).
- Takes effect with the next pipeline run (`--resume` is enough: stage 4 and later run again). Units are renumbered
  as on every run; human edits and decisions follow their text, the translation of the swapped units (and of
  neighbours whose context changed) is redone by the next translation run.
- Winterführer: page 3 is fixed; other pages with regions on one line (cover scraps, the contents pages, short
  fragments) are now read left to right as well.
- Tests: 2 new (`test_reading_order.py`).

## 0.58 — render window: the selection shows where its translation landed

Owner's report: "4. Gefahren des Wintersports" seemed not rendered - it was, four lines lower (the text above it grew),
but the selection outlined the block's place in the original, where other text now stands.

- Rebuilt page: the selected block's translation is outlined where its lines are drawn (solid; one frame per run of
  lines in a column); its place in the original is a faint dashed frame. The original page keeps the solid frame.
- Block tab, body text: "Drawn N line(s) lower / higher than in the original", "Drawn at its place in the original" or
  "Not drawn on this page (the text before it pushed it on)".
- `RenderSession.landed_boxes`, `landed_note`.
- Tests: 1 new.

## 0.57 — render window: translate a unit that has no translation

Owner's report: an illustration turned into text read well, but the Block tab's *Machine translation* button was
inactive - there was no way to send the new text to the model from the render window.

- Block tab: for a unit without a machine translation (an illustration turned into text, a unit never translated) the
  button reads **Translate** and sends that one unit to the model the usual way - `translate.py --only <unit>` with
  the project's translation settings, glossary and figure edits (the other units of `translations.json` are kept) -
  in a worker thread; then the translation is read again, the Translation box filled and the book laid out. A failure
  shows the end of translate.py's output. With a machine translation the button is *Machine translation* as before.
- `Project.translate_command(units=...)`, `RenderSession.translate_unit`, `has_machine`; block info `machine`.
- Tests: 1 new, one GUI test extended.

## 0.56 — heading sizes H1-H4 in corrected text

Owner's request: H1, H2, H3, H4 heading sizes in the render window's formatter.

- Markup `<h1>…</h1>` … `<h4>…</h4>` in a text corrected by hand; buttons **H1 H2 H3 H4** under *Mark selection*.
  The marked words stand on their own line(s) (forced breaks before and after), at the heading size × the size of the
  text they are in (body text: the page's body size; a heading or caption frame: its fitted size), never hyphenated,
  not justified, with a word space of the heading's size. Combine with Bold / Italic / Spaced as usual.
- Sizes: Book tab **H1, H2, H3, H4 ×**, default `2.0, 1.6, 1.3, 1.1` (`project.json` -> `render.heading_sizes`,
  0.5 … 4; `render.py --heading-sizes`, passed by the project's render command).
- Body text: a heading line takes as many line slots as its height needs (1.25 × its size), sitting on the last of
  them; the page fit counts them. Frames count them too; a heading line that does not fit its frame is reported as
  overflow.
- `typeset`: styles `h<n>_<style>` (`Fonts.get`, `Fonts.set_heading_scale`, `base_style`), a typeset line has
  `scale`; `layout.line_need`; `_plan_line` sets a heading line at its size.
- `text_of` closes tags in proper nesting order (`<h2>… <b>…</b></h2>`, before: `</h2></b>`).
- Tests: 4 new.

## 0.55 — forced line breaks in corrected text

Owner's question: a new line typed in the render window's Translation box was set as a space.

- A newline in a text **corrected by hand** (`review/text_edits.json`, Save text) is now a forced line break: the line
  ends there and is set like the last line of a paragraph (not stretched, no hyphen); blank lines do not make empty
  lines. Works in body text (also when the paragraph runs on to the next page: `text_of` keeps the newline), headings,
  captions and frames, with `<i>`/`<b>`/`<sp>`/`<f2>`/`<sup>` tags.
- A newline in a **machine translation** stays a space (a model's stray newline must not break a line;
  `layout._forced_breaks_only_by_hand`).
- `typeset`: break kind `newline` (pieces, styled pieces, the optimum-fit and the greedy breaker, `line_words`,
  `text_of`); a typeset line has `forced`.
- The Translation box's heading says "Enter = new line".
- Tests: 3 new.

## 0.54 — illustrations: remove, or turn into text

Owner's report: on the Winterführer's text pages 2 and 3 stage 1 took text for drawings (line ends "ihre zu- / uns neue
/ freuen. Bei", the page number and heading "A. Allgemeines.", two pieces at the foot of page 3); they were never read by
the OCR and were pasted as German pixels. Owner's decision: no automatic OCR of drawings (many carry letters and
labels) - a human decides per illustration in the render window.

- Render window: a click selects an illustration too. Block tab, section *Illustration*: **Remove** (**Restore** once
  removed or turned into text) and **Turn into text…** (*Edit text…* once it is text), above Apply / Clear.
- *Remove*: the drawing is not drawn (wiped on a scan background) and no obstacle: the lines that wrapped around it get
  the full width; untranslatable scraps read inside it are dropped too. The missing words are typed into the paragraph in
  OCR correction.
- *Turn into text…*: a one-off OCR of the area (Tesseract, the project's language, upscaled) fills a dialog with the
  scan, the role (heading / paragraph / caption) and the text, one line per line of the original. OK makes a text block
  with its own unit `h-<block id>`, placed in the reading order after the text above it; translated like any other unit
  (translate the page); until then its pixels are kept.
- `figure_edits.py` (toolkit-free; `review/figure_edits.json`): decisions tied to the page and the drawing's box (stale
  when stage 1 finds it elsewhere), applied by the render session, `render.py --figure-edits` and
  `translate.py --figure-edits` (the project's commands pass the file). Page adjustments stay tied: a block made from
  an illustration does not change the page's hash.
- Winterführer: page 2's drawing removed, page 3's heading turned into text, the two pieces at its foot removed - the
  lines run over where the drawings were, the heading is set in Polish. The one-off OCR read "A. Allgemeines," but not
  the page number "— 3 —" (type it, or leave it out: it is then not printed).
- Tests: 6 new (`test_figure_edits.py`, one in `test_gui_render.py`).

## 0.53 — body text: no overprinted lines, no holes; a page can end the text before a new chapter

Owner's report: on the Winterführer's full-text pages the translation did not fit. Three layout bugs:

- **Two lines printed on top of each other, the next line slot empty** (`_even_grid`). Slots were numbered from the
  run's first top divided by the page's line pitch; in a block whose lines are closer than the page pitch (22 px
  against 24) two slots got the same number. Page 4: 5 pairs of overprinted lines in "Höchst gefährlich ...", page 1:
  2. Line numbers are now counted from one slot to the next, and a run whose tops do not lie on one straight grid
  keeps its measured tops.
- **An empty line in the middle of a paragraph**: two text lines read by OCR as one tall line left a hole in the
  block's slots. A missing line (1-2) inside a block gets its slot back.
- **The end of the table of contents on page 1 of the text**: page V's entries did not fit and ran on over the blank
  "Notizen" page onto page 1, and everything after drifted a page section later. New page setting **Text ends on
  this page** (render window, *Page* tab; `section_end` in `review/render_overrides.json`): nothing is carried to the
  next text page; what does not fit is drawn below that page's text with a warning ("do not fit before the end of
  the section"). Owner's decision: set by hand, not detected - a page ending a paragraph before a plate looks the
  same to the layout as the end of a chapter before a blank page (the art-history book). Without the mark the text
  runs on as before. *Automatic* clears only the fit, not this mark.
- Winterführer pages 1-5: collisions 9 -> 4 (the rest on the contents pages), drift 14 -> 7; page 1 starts with its
  own text (with page V marked) and page 2 ends where the original ends. Still wrong, separate problems: words taken for drawings in stage 1
  (page 2 top right, page 3 "4. Gefahren des Wintersports") stay as German pixels and are missing from the
  translation; table-of-contents pages are flowed like body text.

## 0.52 — "Find in the text" lands on the flagged word, not on an earlier copy of it

- Owner's report after 0.51: correcting a yellow (watch) word did not turn it green. Clicking a mark put the cursor on
  the first occurrence of its word at or after a rough position, also inside a longer word: `ichn` in `Verzeichnis`
  before the flagged `ichn`, `t` in `Sportplätzen`, `Ort` earlier in the paragraph. Watch flags are mostly real words
  (`suspect`: Fin/Ein, unknown names), which recur, so the cursor often sat on another copy of the word; correcting it
  there changed the wrong place and left the flag open. The position also ignored the automatic corrections before
  the word (`grösseren` -> `größeren` shifts everything after it) and earlier human edits.
- `locate` now maps the mark's offset (in `text_raw`) through the automatic corrections (`unit_edits.current_offset`),
  the saved human edit and any unsaved typing in the editor (`map_offset`), and picks the occurrence nearest to it,
  preferring whole words (`nearest_word`).
- Checked in the real GUI on the Winterführer (Xvfb): click a mark, correct the word at the cursor, save, for 174
  flags on 34 pages (125 uncertain, 49 watch): all turned green; before, 4 of 36 landed on the wrong word.
- If you corrected words after a jump in 0.51 or earlier, check those paragraphs: an edit may have gone to another
  copy of the flagged word.

## 0.51 — correcting one word no longer decides the whole paragraph

- Bug (owner's report): in the OCR correction window, fixing one red word in the editor and saving turned every flag of
  that paragraph green, also the red words below it that nobody had looked at. An edited paragraph counted as reviewed
  as a whole. Now a flag counts as decided by an edit only when the edit changed its word (rewritten, removed, or
  letters added at either end; `unit_edits.edit_touches`); the other flags of the paragraph stay red/orange/blue.
  Flag offsets (in `text_raw`) are shifted through the automatic corrections and compared with `difflib` against the
  human text. Decisions made with the context menu (accept, replace, accept everywhere) are unchanged.

## 0.50 — About window and version numbers

- BookTrans has a version: `0.<pull request number>`, starting with this pull request (#50). Every pull request
  sets `__version__` in `src/booktrans/version.py` to `0.<its number>` and heads its CHANGELOG entry with it
  (`tests/test_version.py` checks the two agree). Numbers only grow and may skip (closed PRs use numbers too); compare
  them by the number after the dot: 0.123 is later than 0.50. Entries below this one are from before versions.
- GUI: Help > About BookTrans (on macOS also BookTrans > About BookTrans) shows the version, the git commit (with
  `+changes` for uncommitted edits), Python and Tk, the repository, and copies that for a bug report. The main
  window's title shows the version.
- `python booktrans.py --version` and `python version.py` print it.

## Unreleased — regions without a readable word are dropped

- Owner's report (second book, *Winterführer durch das Riesen- und Isergebirge*, phone photos): blank pages with
  specks, a crease or paper texture became "text pages" - Tesseract reads the speckle as `Se Sa EEE`, `FE HP LE era`
  (the pink inside cover: 672 regions, 214 of them into translation units). Stage 4 (`mark_noise`) now also excludes a
  region with not one *readable word* (`readable.py`; `exclude_reason: unreadable`): a known German word
  (`ocrfix.Lexicon`) read with confidence >= 60, a known word of 6+ letters not in capitals, a token of 5+ letters read
  with >= 75, or a mixed-case token of 7+ letters read with >= 45 (names in a dot-leader table of contents). A single
  dictionary word is not enough: 27 speckle regions held one by chance (`LAGE`, `IDEE`, `Nase`), all read below 60. A
  page left with no readable region gets `no_readable_text: true` in `document.json` and a log line ("treated as
  blank"). Illustrations are not text regions and are never touched. `exclude_reason` is now copied into
  `document.json` blocks.
- Regions whose lines have no word confidences (old stage files) are not judged; without the dictionaries only the two
  confidence rules apply.
- Winterführer, 34 pages: the speckle regions of the cover (214) and of the title page (39) dropped, 3 pages flagged
  (cover, `Notizen`, and page V, whose text block stage 1 took for an illustration - a separate problem); on the
  text pages only dot leaders, a rule read as `EEE TEE` and a smudge went (6 regions), no real text.

## Unreleased — captions keep their distance from the text below

- Owner's report, page 52: the last caption of the row of drawings (`59 POLICE. PIERŚCIEŃ TRZONU KOLUMNY`) nearly
  touched the paragraph under it. A caption could grow into the free space down to one glyph height above the next
  block. Now it keeps 60 % of the printed gap (`CAPTION_KEEP_GAP`). Where it still does not fit - here a 74 px column at
  the page edge, four lines unavoidable - and a body paragraph is below, the caption takes up to two body lines and
  the text starts lower (`floors` from the captions, laid out before the body flow). Before, such a caption overflowed
  and pulled the size of all captions of its page down.
- Test book and scans 0008-0010: only pages 52 (the paragraph starts a line lower; the row's captions at the book's
  caption size, 11.9 px instead of 10.8) and 53 (takes that line in the room it had at its foot; the page break
  is unchanged) change. Takes effect with the next render.
- Tests: 2 new.

## Unreleased — small-type notes under the last paragraph

- Owner's finding on page 70: the two-line "Literatur:" note in small type under the chapter's last paragraph was set as
  body text; the column flow put its first line under the paragraph above, at body size, and the rest in its own frame
  (a break after "Kurt"). The footnote rule (`stage2.mark_foot_notes`) only looked in the lower half of the page; the
  note starts at 46 %. Now a run of smaller lines at the foot of a column counts anywhere when body text stands above it
  in the column (the lower-half condition remains for a page without body text above). It is then a note set at its
  own size in its own frame. Test book and scans 0008/0009: no line changes role. Takes effect when stages 1-2 run
  again for the spread (*redo* 0010).
- Tests: 1 new, 1 adjusted.

## Unreleased — page numbers on short pages

- Owner's report: page 70 lost its number again. The chapter ends half way down the page, and the number is printed
  where the full pages have theirs, ~500 px below the last line - beyond the reach `marks.find_marks` measures from the
  content (a fifth of the page height). Now a page-number sized mark in the bottom or top quarter of the page counts at
  any distance, when only blank paper lies between it and the content. Test book and scans 0008-0010: only page 70
  changes. Takes effect when the document is rebuilt (any pipeline run, also *Keep finished spreads*).
- Tests: 2 new.

## Unreleased — redo chosen spreads

- Owner's finding: after the footnote fix a `--resume` run changed nothing - it keeps every finished spread, so detection
  fixes never reached them (and the footnote entry below wrongly said they would). New `booktrans.py --redo
  0010,0012-0014` (implies `--resume`): the listed spreads' `stages/<scan>` folders are deleted and run again, the others
  are kept, then the document is rebuilt. Scan names or numbers, ranges, `.tif` optional (`spreads.py`); a name matching
  no scan stops the run before anything is deleted.
- *Run pipeline* window: the `--resume` checkbox became **What to process** - everything from scratch / keep finished
  spreads / keep finished spreads, but redo: [field] [Choose…]. *Choose…* lists the scans with their state (done,
  incomplete, new); the selected page's scan is suggested in the field; the warning line names the spreads and what a
  redo can invalidate (corrections and text edits of blocks whose German text changes; those are translated again).
- Tests: 10 new.

## Unreleased — footnotes are text, not a drawing

- Owner's report: the footnotes on scan 0010 (p71) were found as a line drawing and rendered as a picture. Two causes:
  one note line is letter-spaced in a thin face that the scan breaks into 1-px stems (no piece looked like a letter),
  and the footnote rule joined it into a "drawing". Now the text-line glyph tests also run on 3x3 and 5x3 closings of
  the ink, and a line-drawing candidate whose box is mostly text-line ink is dropped (real drawings: 0-15 %, the footnote
  block 77 %). Test book and scans 0008/0009: stage 1 regions unchanged.
- Footnotes are now recognised wherever they start (`stage2.mark_foot_notes`): small lines at the foot of a column, in
  the lower half of the page, after a gap wider than the leading. Before, only lines in the bottom 18 % of the page
  counted, so on p71 five of six note lines were merged into the body paragraph. Each note becomes its own block.
  Test book: no line changes role. Takes effect when stages 1-2 run again for the spread: from scratch, or *redo* for that scan (next entry); `--resume` alone keeps finished spreads as they are.
- Tests: 6 new.

## Unreleased — font B, superscripts, marking text in the render window

- Markup `<f2>…</f2>` (**font B**, another typeface - scan 0010 sets the Latin quotation in a different face) and
  `<sup>…</sup>` (superscript note numbers) next to `<i>`, `<b>`, `<sp>`; tags may nest. `Fonts(..., f2=)`,
  `render.py --f2-font`, project `render.f2_font`, *Font B* in the Book tab below Italic (empty = the regular font).
- Render window, Block tab: *Mark selection* - Italic, Bold, Spaced, Font B, Sup, Plain - wraps the selected words (or
  removes tags); saved as a text correction. Human texts may use every tag (`translate.tag_problems(allowed=...)`),
  balanced; the model's answers still only `<i>` for titles.
- Owner's decision: no automatic detection of emphasis or typeface changes (false positives).
- Tests: 5 new.

## Unreleased — page numbers on plate pages

- Owner's report: page 69 (two photos with captions, no body text) lost its page number. `marks.find_marks` needed text
  columns, which a plate page has none of, and looked only 130 px below the content - the pictures ended 180 px above
  the number. Now plate pages use the content's width, and a page-number sized mark (8-40 px tall, not a speck) counts up
  to a fifth of the page height away; rules are not looked for on plate pages. Test book: page 55 gets its number too.
  Takes effect with the next pipeline run (the document is rebuilt even with *resume*).
- Tests: 1 new.

## Unreleased — render: space between a picture and its caption

- Owner's finding: on pages 62, 63 and 69 the captions touched their pictures. A general rule now keeps at least half the
  caption size of paper between a caption and the picture above or below it (`layout._keep_clear_of_figure`, measured
  against the figure's crop); the caption moves only as far as the free space on its other side allows.
- Tests: 1 new.

## Unreleased — edge margin setting

- Pipeline setting *Edge margin* (`params.edge_margin`, *Run pipeline* window, `booktrans.py` / `stage1.py
  --edge-margin`): `auto` (default) detects the stacked page edges; a number of px overrides the detection on the outer
  side(s) (`0` = nothing ignored). Checked 0-400; projects made before have `auto`.
- HANDOFF generality list: the book-edge and photo-growing thresholds were tuned on this book.
- Tests: 2 new.

## Unreleased — stage 1/2: scan 0009 (fainter page edges, pale photo parts, photo edge junk)

- Scan 0009: the stacked page edges on page 68 are partly faint and broken: an edge line now needs an unbroken run of
  8 % of the page height (was 25 %); the band was found only to 47 px, now to 71 px.
- Page 69: the lower photo's right half is pale stone; the photo box grows over it (up to 200 px per side; a pale stripe
  inside a photo up to 4 px is crossed; the paper grey beside a side is now the 75th percentile, so a bright gutter
  highlight does not make the paper look dark; a strip is paper with 40 % paper-like pixels). Both captions are found.
- Stage 2: a low-confidence line lying 40 % or more over a figure is dropped (a photo's bottom edge read as
  `IE Er EEE SE` where the figure mask stops at the caption under it).
- Test book: additionally page 62's text region no longer starts in the book edge (the `| N` noise blocks there).
- Tests: 2 new.

## Unreleased — stage 1: stacked page edges, light parts of photographs, hairlines

- Owner's report (scan 0008, page 66): the stacked page edges at the outer side (wider than the fixed 65 px margin) were
  OCR'd into junk blocks and drawn; the photo's light lower part plus its caption became one "line drawing", so the
  caption was lost. `illustrations.book_edge` / `page_ignore_margins` widen the outer margin over the edge band;
  `grow_halftone` grows photographs over their light parts (local paper grey per side); `stage1.thin_line` drops
  hairline "text" candidates.
- Effect on the 14-page test book: page 58's junk caption on the margin (`[REEL LER ENT SER`, a crease) is gone; page 55's
  upper photo includes its light sky and the sky is no longer a junk "caption"; no other region changes.
- Takes effect when stage 1 runs again: run the pipeline without *resume* (or delete the scan's `stages/<name>` folder).
- Tests: 3 new.

## Unreleased — cache misses explained; OCR decisions follow their text

- Owner's report: after adding one TIFF the whole book was translated again. The translation cache key contains the
  prompt and the rules file, so a rules change since the last run (here most likely the titles rule, PR #28) re-translates
  every unit - by design, but silently. Now every cached answer keeps short hashes of its parts, the cache remembers the
  last run's prompt / rules / model, and the run says why a unit was not cached (per unit, a `NOTE` at the start, a summary
  at the end). `cache_explain.py <project>`: for an older cache, which git version of the prompt / rules / glossary the
  cached answers were made with.
- OCR decisions (`review/ocr_decisions.json`) keep a fingerprint of their unit's OCR text; `ocr_decisions.remap` (GUI load,
  `ocrfix.py run --decisions`) moves them to renumbered units and sets aside those whose text changed, instead of
  applying them to whatever unit has the old number.
- Tests: 2 new.

## Unreleased — fix: clicks on the page views

- The real cause of "a click zooms the page and selects nothing" (owner's event log, macOS Tk 8.6.17): the zoom keys
  were bound as `'<%s>' % key`, and `'<1>'` is Tk's short form of **mouse button 1**. That binding replaced the click
  handler of the render window's and the correction window's page canvas: every click zoomed to 100 %, no click selected a
  block, and a drag never started. Now `'<Key-1>'` (and `Key-0`, `Key-plus`, ...). It was on every platform; the GUI
  tests called the click handlers directly and missed it - a new test sends real button events to a mapped window.

## Unreleased — macOS: clicks in the page views

- Owner's report (macOS): a click on the render window's page zoomed it in and never selected a block; no pan either.
  Buttons 4 / 5 were bound as the scroll wheel everywhere; that is right only on X11. Now `gui_widgets.bind_wheel` binds
  them on X11 only (render and correction windows).
- `BOOKTRANS_DEBUG_EVENTS=1`: the page canvases print every mouse event they get (type, button, modifiers, wheel delta,
  position) and the Tk version to the terminal (`gui_widgets.debug_events`).

## Unreleased — render window: block clicks

- Owner's report: clicking a block in the render window selected nothing (not reproduced on Linux with real X clicks).
  A click may now move up to 8 px (was 4: a trackpad click often moves a little and counted as panning); the status line
  says when there is no text block under the click, and an error while selecting is shown there instead of only on the
  terminal.

## Unreleased — correcting the translation by hand

- Render window, Block tab: the block's Polish is editable; *Save text* / *Machine translation*; the German original
  below it; the translation checks warn (punctuation, markup) but do not block; the Book tab counts corrections and
  lists orphaned ones (*Show…*, *Delete them*).
- `text_edits.py`: corrections in `review/text_edits.json`, one whole text per unit, keyed by a fingerprint of the German
  it was translated from (unit numbers change on a pipeline run, the German does not); unit and time only for reading;
  a correction whose German changed is orphaned, not applied and not deleted; one backup per save.
  `translations.json` is never touched, so a new translation cannot overwrite a correction.
- `render.py --text-edits`, passed by the project's render command; `RenderSession.set_text` / `revert_text`.
  *Clear project data* counts the file as review work.
- Tests: 6 new.

## Unreleased — one central glossary for all books

- **Central glossary** (`glossary_store.py`): a folder outside the repository, default `~/BookTrans/glossary`
  (`~/.booktrans/config.json`, `$BOOKTRANS_GLOSSARY`), seeded from the repository's `glossary/` on first use. A project's
  own layer `review/glossary.csv` is read first and wins; *Promote to central*. Rejected words in `rejected.csv`.
  The translation setting *Glossary* blank = project layer + central (was: the repository's files); `translate.py`
  without `--glossary` reads the central glossary.
- **Harvest** (`glossary_harvest.py`, `translate.py --harvest FILE`, `Project.harvest_command`): per translated unit the
  model lists the names and terms and the Polish forms used; known, rejected and invented words are dropped; the rest
  aggregated into `review/glossary_candidates.json` (cached per unit).
- **Import** of `german,polish` name lists into the central `places.csv` (ambiguous names marked, existing entries kept).
- **GUI**: Project > *Glossary…* (`gui_glossary.py`): entries of both layers (search, add, edit, delete, promote, import,
  central folder), candidates (accept into central or this book, edit and accept, reject, collect); *Run translation*
  has "collect glossary candidates".
- Seed fix: `Barzdorf` = **Bernartice** (Bernartice u Javorníka), not Bartultovice (= Batzdorf).
- Tests never touch the real glossary or configuration (`conftest.py`). GUI tests can run in the sandbox with
  `/usr/bin/python3.12` under `xvfb-run` (HANDOFF section 10). Tests: 9 new.

## Unreleased — docs: searchable vector PDF planned

- `RENDERING.md` → *TODO: searchable vector PDF*: the agreed approach (real text drawn from the layout plan with embedded
  fonts via reportlab, images for figures / background / kept text), the rejected alternative (invisible text layer over
  image pages), and what to check. Not started; `HANDOFF.md` roadmap points to it.

## Unreleased — render: page position (original / centered)

- `render.py --page-position original|centered`, project `render.page_position` (default `original`), *Page position* in the
  render window's Book tab. `centered`: one page size for the book (the medians), the content centred horizontally by its
  text column and level at the book's median top, for a PDF edition; `original` keeps the scan's left / right page
  margins, for print (`render.page_frame`). The GUI preview, outlines and clicks follow the shift
  (`RenderSession.shift`).
- Tests: 2 new.

## Unreleased — render: caption leading

- Owner's finding: page 52's longest caption touched the paragraph below (4 lines at the original 14.5 px pitch, the
  frame held 3). A caption set smaller than its original glyphs now closes its line pitch in proportion and counts the
  free space at that pitch; its lines go on an even grid. Page 52: all captions at 10.8 px with one leading, the long
  one fits in 4 lines without overflow, clear of the text.
- `layout.caption_geometry` also returns the free space in px.

## Unreleased — translation: titles of cited works

- Rule in `prompts/translate_rules_pl.txt`: titles of cited books, articles, journals stay in their original language
  and spelling, in italics (`<i>…</i>`, which the renderer sets in the italic font), the reference in Polish citation
  form ("Zob. Richard Hamann, <i>Deutsche und französische Kunst im Mittelalter</i>, t. II, 1923."). Claude already kept
  that title untranslated on its own; the rule makes it dependable.
- `translate.tag_problems`: only balanced `<i>` is allowed in an answer; another tag or Markdown emphasis makes a retry.
- The rules file changed: the next translation run sends every unit again.
- Tests: 1 new.

## Unreleased — translation: punctuation rules

- Owner's finding: "... z owych czasów, - chodzi tu w istocie o kościoły -, zostało ..." (the old German print's `, -`
  around an inserted phrase carried over). `prompts/translate_rules_pl.txt`: no two punctuation marks together, an
  inserted phrase set off by dashes or by commas (never both), the dash is the Polish short dash `–` with spaces (no `—`,
  no spaced hyphen), the hyphen only inside words. `translate.punctuation_problems` checks every answer; a hit makes a
  retry naming the rule, what is left is flagged.
- The rules file is part of the cache key: the next translation run sends every unit again.
- Tests: 1 new.

## Unreleased — GUI: app icon

- `assets/booktrans_icon.png` (512 px, drawn by `assets/make_icon.py`: an open book, grey type on the left page, red on
  the right, an arrow turning the page): the icon of every window and, on macOS, the Dock icon (`gui.set_app_icon`,
  `iconphoto`). With PyObjC installed (optional) the macOS menu bar says *BookTrans* instead of *Python* (`gui._mac_app_name`).

## Unreleased — captions

Captions were the weakest part of the rendered book (owner's review of the 14-page test book). Changes, in the order they
were made:

- **Renderer.** One caption size for the book (`layout.caption_bases`: the median fitted size of all captions near the
  book's median glyph height) and per page one size for all its captions (the smallest any of them needs); a caption takes room from
  the free space around it and follows its figure (`layout.caption_geometry`: flush towards a picture it stands beside,
  centred / flush under one, first within the picture's width); captions and headings are never hyphenated
  (`typeset(..., hyphenate=False)`); one line kept when 90 % of the size allows it. Line drawings are composited
  ink-only (no paper rectangles, `render.is_line_drawing`). **Final pages at 300 DPI** (`render.py --dpi`, project
  `render.output_dpi`, *Output DPI* in the Book tab): text was drawn at the working scale (~120-135 DPI) and looked pixelated.
- **Pipeline (stages 2 and docmodel; takes effect when stages 1-2 run again).** The figure mask stops at a caption touching
  the picture; caption pieces on one row under one figure are joined when the gaps hold ink; every caption is read again
  from its own enlarged strip (`--psm 7`, kept when better); junk pieces are dropped (`captions.py`). Body-size mixed-case
  text beside a picture is no longer a caption (`stage2.caption_sized`; page 59's body was one 24-line caption).
  Letter-spaced capitals are no longer taken for a rule (`marks.is_rule`; page 62's `ZIEGENHALS` and page 63's caption were
  "rules"). Figure crops stop at a caption (no old caption pasted back).
- **OCR correction window: Captions…** — the caption row enlarged, *Read again*, *Join with next*, *Apply* into the review
  JSON (`caption_tools.py`, `gui_correction.CaptionDialog`). An emptied unit is skipped by `translate.py` and neither drawn
  nor kept by the renderer.
- On the test book: page 55 `Br U, MAR AL DER MKCHE` -> `45 RAUDEN OS, WESTPORTAL DER KIRCHE` (printed 43), page 62
  `OS, HAUPTPORTAL ...` + a rule -> `49 ZIEGENHALS OS, HAUPTPORTAL DER KATHOLISCHEN KIRCHE` without the old caption showing,
  page 52 captions one size, drawings without paper patches, sharp caption text. Page 59's caption (beside its picture, one
  full line in German) needs two lines or 90 % size in Polish: it now stays one line at the shared size when possible.
- Tests: 17 new.

## Unreleased — GUI: clear project data; input folder of an open project

- **Input folder** shown in the header (path, TIFF count and size, or "folder not found") and at the top of *Run pipeline*; **changeable** with Project > *Change input folder…* or *Change…* in the run window. Shows what the new folder holds and warns when the project has a result from the old one (run without `--resume`, which the run window then unticks, or clear the project data). `Project.set_input_dir`, `Project.input_change_warnings`.

- **Project > Clear project data…** (`gui_dialogs.ClearDataDialog`): removes the results of processing for a fresh start, the settings in `project.json` stay. Ticked by default: pipeline output, translation, rendered pages; optional: the translation cache and the review work (unit edits, OCR decisions, render adjustments; asks again before deleting them). Shows sizes; refuses while a run is going; closes the correction and render windows first.
- `Project.data_parts()` / `Project.clear_data(keys)`: only paths inside the project folder, a symbolic link loses the link and not its target, `project.json` never.
- Fix: the Project menu's enable/disable loop now skips separators.
- Tests: 4 new (278 passed).

## Unreleased — stage 2: stray marks no longer cut paragraphs

- **Cause of the split on page 62** ("Bei der im Jahre 1900" | "erfolgten Restauration ..."): a margin mark read as a line `)` at x 800, sorted between the two lines, passed the *first-line indent* test (it starts 570 px right of the column edge) and started a new paragraph; the next line, starting in lower case, then stayed with the `)`. Same at `Ef` ("erneuert | worden") and `5` ("völlig | neu eingebaut").
- `stage2.mark_paragraph_breaks`: stray marks (narrower than 12 % of the widest line, at most 2 letters or digits) take no part in the break tests and the column's edges and pitch are measured without them; among the text lines they stay in their paragraph (`stray_mark`), apart from it (a page number below the text) they are a region of their own (`isolated_mark`).
- Takes effect when stages 1-2 run again (`booktrans.py` without `--resume`). Without that, stage 4 (since the previous change) joins the split parts into one unit, so translation and rendering are right, but the blocks in `document.json` stay split.
- Tests: 2 new.

## Unreleased — GUI: the render window

- **Render window** (`gui_render.py`; header button *Render pages…*, Project menu, `Cmd/Ctrl+Shift+P`): page list with each page's fit and check counts; the rebuilt page beside the scan (or either alone), zoom with sharp text (drawn at the zoom on screen), drag, click a text block to select it; outlines for the selection, collisions / overflow, adjusted blocks, optionally all blocks. Tabs: **Book** (font, bold, italic, letter-spacing, size, word space, paragraph indent, page fit, background, ink, final resolution; fonts in use, ink match, base size), **Page** (the page's fit, size factor / letter-spacing change by hand, the page's checks), **Block** (how the block is set, size / letter-spacing / word space / max width / alignment for frames, keep original, the Polish text). Every change is saved at once (`project.json` -> `render`, `review/render_overrides.json`) and the book laid out again in a worker thread. Reloads after a pipeline or translation run.
- **Render book…** (`gui_run.RenderRunWindow`): pages, resolution, PDF -> `<project>/render/`; *Output folder*.
- `render_session.py` (toolkit-free): load, lay out, draw a page at any scale, block under a point, adjustments, settings.
- `render.draw_page(..., scale=)`: draw a page at any scale. `render.py --pages` with no matching page is an error (pages are the document's numbers). `Project.render_command(..., pdf=True)`.
- `gui.py --demo` writes a synthetic translation (`gui_demo.make_demo(translate=True)`).
- `ADR-022`: the preview runs in the GUI process, the full render is a subprocess.
- Tests: 11 new (`test_render_session.py`, `test_gui_render.py`; 272 passed).

## Unreleased — stage 4: repair of stage 2 region errors (page 62)

- **Noise regions** (`|`, `N`, page and figure numbers, strips at the page edge) are excluded from translation (`exclude_reason: noise`).
- **Stray-mark lines** (`)`, `Ef`, `5` from margin marks) are left out of the unit text; `pageindex.replay` skips the same lines (word marks stay exact).
- **Paragraphs split on a page are joined**: consecutive body paragraphs of one column, when the first does not end a sentence and the second starts with a small letter or the first's last line is full. Across pages the small-letter rule stays (scans may skip pages).
- A **caption of 4+ lines at body size** counts as a body paragraph for linking.
- On the 14-page test book: page 62's paragraph translated in four fragments is one unit again, the page 62 -> 63 link goes to the right paragraph (the translation no longer repeats "Podczas gdy"), 74 -> 56 units. Rerun: `booktrans.py --resume` (keeps stages 1-3), then translate the changed units.
- Tests: 5 new (261 passed).

## Unreleased — render: fixes from the first real book

- Rendered the owner's 14-page test book (Claude translation). Fixes:
  - **Scan noise read as text** (`|`, `N`, page or figure numbers as paragraphs) is never typeset: dropped outside the text column, kept as pixels inside; a unit joined to such a block starts at its real text.
  - **Stray marks read as lines** (`)`, `Ef`, `5`) get no slot; the line pitch is measured from the real lines.
  - **Overlapping blocks** give one slot per line; each run of slots is put on **one even line grid**.
  - A **caption / footnote of 4+ lines at body size** is set as body text (`reclassified`); paragraph blocks narrower than 30 % of the column are fixed frames.
  - **Ink**: `typecolour.match_ink` matches the scan's darkness (hue from the median ink colour, shade solved from a coverage mask); the "darkest pixels" rule gave near-black because the scanner clips stroke cores. `fontcheck.py` now sets candidates in black (darkness >= 1 needed).
  - **Speed**: the line breaker's memo ignores the line number for uniform widths (a 21-line ragged frame took 20 s); the 14-page book renders in 8 s.
- `typecolour.py`: darkness, scan metrics, block setting, ink matching (shared by `render.py` and `fontcheck.py`).
- Tests: 5 new (256 passed).

## Unreleased — render: configurable default font

- **Default font in `config/fonts.json`** (Crimson Text Regular / SemiBold / Italic, as before); `BOOKTRANS_FONTS` points to another file. Used by `render.py`, `booktrans.py`, projects without `render.font`, and as `fontcheck.py`'s reference. `envcheck.py` checks the configured default instead of a fixed list of Crimson Text files.
- Tests: 1 new (251 passed).

## Unreleased — render: PDF, emphasis runs, memory

- **`render.py --pdf [NAME]`** (`render(pdf=, pdf_dpi=)`): the drawn pages as one PDF, written page by page (JPEG), page size from the pixels at 120 DPI x the drawing scale (the book's physical size for the 600 DPI scans) or `--pdf-dpi`.
- **Emphasis inside a paragraph**: translations may use `<i>`, `<b>`, `<sp>` (letter-spaced Sperrsatz, +0.16 em), also inside a word; measured per run, carried across pages with their tags, drawn in the run's font; headings in capitals keep the tags. Plan words in another style carry `{style, track, join}`. Not yet produced by stage 2 / the translation prompt.
- `render()` no longer holds every original and rebuilt page in memory (a whole book at full resolution would not fit): per-page comparisons are written as each page is drawn, `compare.png` from small copies.
- Tests: 4 new (250 passed).

## Unreleased — render: ink and fonts; fontcheck.py

- **`--ink auto`** (default; project `render.ink`): the text colour is measured from the scan (darkest tenth of the ink pixels in the text blocks), stored in `report.json` and `layout.json`.
- **Font families**: without `--bold-font` / `--italic-font` the siblings of `--font` are used, else the regular font (before, any `--font` was mixed with Crimson Text's bold and italic). **Variable fonts**: `path@weight`.
- **Crimson Pro** bundled (Light, LightItalic, Regular, Italic, SemiBold; static instances, SIL OFL, `fonts/OFL-CrimsonPro.txt`).
- **`fontcheck.py`**: specimen sheets (scan vs each candidate setting the original text in the original line boxes) and per-font width / x-height / darkness / tracking with a score, to choose the font on the real scans.
- Font ratios include the x-height and are cached; the font cache is bounded.
- Tests: 2 new (246 passed).

## Unreleased — render: settings and human adjustments

- **Render settings in `project.json`** (schema 1.2; older files load with the defaults): `render` = background, resolution, fonts, tracking, size scale, word space, paragraph indent, page fit, ink; `project.check_render`; `Project.render_command(pages, resolution)` → `<project>/render/` (outside `pipeline/`), with `review/render_overrides.json` when it exists.
- **Adjustments** (`render_overrides.py`, `render.py --overrides FILE`): per block `size_scale`, `tracking_em`, `word_space`, `anchor`, `max_width`, `keep_original`; per page `size_factor`, `track_delta_em` (replace the automatic body fit). Tied to a hash of the OCR text: stale entries are not applied and are named. `report.json`: `adjusted` per fixed frame, `kept_by_hand`.
- Tests: 6 new (244 passed).

## Unreleased — render: checks

- **`report.json` checks** (`layout.check_plan`): `collision` (a line over a figure, graphic, kept text, another block's lines, or off the page; also a warning), `overflow`, `drift` (paragraph on a later page than in the original), `blank` (empty slots at a page foot), `loose` / `tight` justified lines (word space > 1.6x / < 0.8x natural); `check_summary` per page. The CLI prints the totals.
- Plan lines carry `stretch` (justified word space / natural).
- Tests: 3 new (238 passed).

## Unreleased — render: layout plan, line slots, page-synchronised flow

- **Rendering in two steps** (ADR-021): `layout.py` computes a **layout plan** of the whole book (every line: unit, block, style, size, letter-spacing, x, baseline, words with widths, justification gap; per page the kept and wiped blocks and the body fit), written as `layout.json`; `render.py` draws a page from it (`draw_page(doc, plan, page_index)`). `typeset.py` holds the line breaking (moved out of `render.py`, which re-exports the old names). `render()` keeps its signature.
- `render.py --pages 3,5-7`: draw only these pages (the layout still covers the book). `--no-page-fit`: one body size for the book (shrink only).
- **Body text through line slots**: every original body line is a slot (regularised top, column edges, narrowed by a figure beside it); the Polish lines go into the slots in column order. Fixes: a figure between two paragraphs was overprinted by the second paragraph; a text label inside a figure (a text block without a unit) moved the top of the body; two-column pages and text beside a picture now work; an untranslated body paragraph's slots were reused by the flow and overprinted.
- **Flow kept in step with the pages**: a paragraph never starts before its original page; size and letter-spacing are fitted per page (cost of delay, empty slots, orphan/widow, carried lines, change from the previous page; one page of lookahead). Orphans and widows are avoided. Warnings: paragraphs pushed to a later page, empty slots at a page foot, overflow after the last page.
- Text blocks without a unit outside figures keep their original pixels (on a paper background they vanished).
- Paper colour estimated from the page when `layout.paper_color_rgb` is missing.
- Speed: piece widths are measured once per text at a reference size and scaled; a 60-page synthetic book lays out in 3.5 s.
- `report.json`: body units have `original_page`; pages have `blank`, `size_px`, `tracking_em`, `delayed`.
- Tests: 12 new in `test_layout.py` (235 passed).
- Docs: `RENDERING.md` rewritten; `DECISIONS.md` ADR-021; `HANDOFF.md`.

## Unreleased — translate: --force

- **`translate.py --force`**: ignores cached answers for the selected units (`--only` / `--pages`; otherwise the whole book) and asks the model again; the new answer replaces the cached one. For a translation you do not like: without it a repeated run returns the same cached answer.
- GUI, *Run translation*: per-run checkbox *re-translate* (`--force`); with no pages given it asks first, since the whole book would be sent again. `Project.translate_command(..., force=True)`.
- Tests: 223 passed (was 221).
- Docs: `HANDOFF.md` brought up to date (status, pipeline diagram, repository map, translation section, roadmap, GUI section in date order); `DECISIONS.md` ADR-019 (Claude Code as translation engine) and ADR-020 (translation output in the project, outside `pipeline/`).

## Unreleased — gui: translation settings and Run translation

- **Run translation…** (button next to *Re-run OCR correction…*, Project menu, `Cmd/Ctrl+Shift+T`; `gui_run.TranslateWindow`): runs `translate.py` on the book with the project's translation settings -> `<project>/translation/translations.json` (outside `pipeline/`, so a full pipeline run cannot delete it; the answer cache is `translations.cache.json` beside it). Per run, not saved: pages (`3`, `1,4-6`, blank = whole book) and dry run. Live log, Stop; the header then shows "translation: N of M units, K flagged".
- **Translation settings in `project.json`** (schema 1.1; a 1.0 file loads with the defaults): `provider` (`claude-code` default, `openai`, `anthropic`), `model` (blank = the engine's default), `endpoint` (openai/anthropic), `glossary` (CSV files separated by `;`, relative to the project; blank = `glossary/*.csv`), `source` (`corrected` / `raw`), `timeout`, `retries`, `no_think` (openai). Validated (`project.check_translation`); `Project.translate_command()` builds the command.
- The window warns, and asks before starting, when the translation would not see your work: no `document.corrected.json`, or `review/unit_edits.json` / `ocr_decisions.json` newer than it (`Project.translation_warnings`). Unsaved correction windows are asked about as for the other runs. One run window per project: pipeline, OCR correction and translation never run together.
- `translate.py --pages 1,3-5`: translate the units on these pages.
- Fix: a partial `translate.py` run (`--only`, `--pages`) rewrote `translations.json` with only the selected units; it now keeps the other units (document order). And it took the paragraph context only from the selected units, so the first one got a different prompt and cache key than in a full run; the context now comes from the whole book.
- Fix: `translate.py` failed when the output folder did not exist; it is created.
- `gui_run.py` refactored: `ProcessWindow` (Start/Stop, log) under `RunWindow` and `TranslateWindow`.
- Tests: 221 passed (was 212).

## Unreleased — gui: re-run OCR correction; --resume for a single TIFF

- **Re-run OCR correction…** (button next to *Run pipeline…*, Project menu, `Cmd/Ctrl+Shift+O`): runs only stage 5, `ocrfix.py run <book>/document.json` with the project's OCR-correction mode and `--edits review/unit_edits.json --decisions review/ocr_decisions.json` (`project.ocrfix_command`), in the run window (mode `ocrfix`: live log, Stop, the page list reloads at the end). Saved edits and decisions reach `document.corrected.json`, the file `translate.py` reads, in seconds instead of a stage-4-onwards pipeline run. Errors are named (no `document.json` yet, OCR correction switched off).
- Both run modes ask before starting when a correction window has unsaved changes (they are not in `review/` yet, so the run would not see them). Only one run window per project: a running pipeline or correction is never replaced, an idle window of the other mode is.
- Fix: **`booktrans.py --resume` with a single TIFF** (a project whose input folder holds one TIFF) was ignored: the single-file path deleted the result folder and redid stages 1-4, and the GUI showed no warning because `--resume` was ticked. `process()` now keeps stages 1-3 when `stages/s3` is complete and redoes stage 4, `document.json` and stage 5, as for a book.
- Tests: 5 new (212 with the OCR dictionaries fetched).

## Unreleased — translation through Claude Code

- **`translate.py --provider claude-code`**: translates through the Claude Code CLI with your Claude subscription (no API key): one headless call per unit (`claude -p --output-format json --model opus --system-prompt … --tools "" --strict-mcp-config --no-session-persistence`, prompt on stdin, in an empty temporary folder). Same prompt, glossary, checks, retries and cache as the other providers. `--model` takes an alias (`opus`, the default, or `sonnet`) or a full id; `--claude-bin` (default `$CLAUDE_BIN`, `claude` on PATH, `~/.local/bin/claude`); `--claude-args`; `ANTHROPIC_API_KEY` is removed from the CLI's environment so the subscription is used (`--claude-use-api-key` keeps it).
- Errors: a missing login stops at once with a hint to `/login` (the CLI calls it a "temporary network issue", so it is recognised before the retry rule); overload / 5xx is retried; a **usage limit stops the run**, keeps `translations.json` and the cache, and the same command continues later. Token counts are logged and totalled; the CLI's `total_cost_usd` is reported as a notional `reported_cost`.
- `envcheck.py`: new group *Translation* shows the Claude Code CLI and its version (only `info` when it is missing).
- Docs: `TRANSLATION.md` (new section), `HANDOFF.md` section 7b. Tests: 207 passed (was 201).

## Unreleased — fix: deskew on pages with too few text lines

- `deskew.estimate_geometry` returned early without `edge_model` when a page had fewer than `MIN_LINES` usable lines, so `stage1.py` failed with `KeyError: 'edge_model'` while logging (seen on a sparse right-hand page). The key is now always present (`'none'` for an untouched page); test extended.

## Unreleased — gui: approve or replace flagged words

- **Decide about a flagged word in the correction window**: right-click (Ctrl+click on a Mac) a red or amber mark: *Accept as it is*, *Replace with* one of its candidates, *Accept „word" everywhere*; a decided flag offers *Undo my decision*. The **Accept as is** menu above the page accepts all watch words, or all uncertain and watch words (after a confirmation), of the page at once. The mark turns green at once and the page counts follow; the hover text says what was decided.
- Decisions are stored in `review/ocr_decisions.json` (new `ocr_decisions.py`, toolkit-free), outside the folder `booktrans.py` deletes. `ocrfix.py run --decisions FILE` merges them with `ocr_review.json` (the decisions win; `"="` accepts a word as it is), `booktrans.py --decisions FILE` passes it on and the GUI's Run pipeline always does, so the next run with `--resume` puts them into `document.corrected.json`; until then the GUI shows them as decided only. A flag key is `unit|token|occurrence`; unit ids are stable unless stages 1-4 are re-run on different input.
- Marks JSON: new key `decision` (`null`, `accepted`, `replaced:<word>`, `word accepted`).
- Tests: 201 passed (was 192).

## Unreleased — gui: search in the editor

- **Find** box above the editor text of the OCR correction window: every match (case-insensitive) is highlighted, `k of n` is shown, Enter / Shift+Enter (or the arrow buttons) go to the next / previous match and wrap around, `Cmd/Ctrl+F` focuses the box, Esc returns to the text. Matches are collected again on every step, so it keeps working while the text is being edited, and after Prev/Next page or Save refilled the editor.
- Tests: 192 passed (was 190).

## Unreleased — gui: page navigation, text editor (stage C), edits applied by ocrfix (stage D)

- **Prev / Next** in the OCR correction window (buttons, PageUp / PageDown): the window moves to the neighbouring page, the page list follows; a page that already has its own window is brought to the front instead.
- **Editor** below the page image: the page's review JSON (units with `text_raw`, read-only, and `text`), with undo. *Save* (`Cmd/Ctrl+S`) checks the JSON (only a unit's `text` may change; errors are named), stores the changed texts in `review/unit_edits.json` and re-marks the page: the open flags of an edited unit turn green (reviewed). *Revert* drops unsaved changes. Unsaved changes are asked about before leaving a page, closing the window, switching or closing the project, or quitting. **Clicking a mark** puts the cursor on its word in the text.
- **`unit_edits.py`** (new, toolkit-free): the edit store (an edit is tied to the sha1 of the unit's `text_raw`, survives renumbered unit ids, is *stale* and not applied when the OCR text changed), `apply_edits`, `revert`, `validate_review`. Edited units carry `ocr_edited` and `text_ocrfix` (the pipeline's text) in the corrected document.
- **`ocrfix.py run --edits FILE`** applies the saved edits after the automatic correction; `booktrans.py --edits FILE` passes it on and the GUI's Run pipeline always does, so a re-run (`--resume` redoes stage 4 onwards) reproduces the human texts in `document.corrected.json`, which `translate.py` reads.
- Fix: `booktrans.py` accepted `--aggressive-ocr-fix` but never passed it to `ocrfix.py`; it does now.
- Fix: a GUI hang. Python could finalise a tkinter variable or image (of a closed window) in the loading thread, and a Tk call from another thread blocks. The cyclic garbage collector now runs only in the main loop (`gc.disable()` + a timer), and page images are `SafePhoto`s that are released by the main thread.
- Tests: 190 passed (was 167).

## Unreleased — gui: dark theme, zoom

- **Dark theme everywhere** (`gui_widgets.apply_dark_theme`): one palette (`BG`, `PANEL`, `FIELD`, `FG`, `MUTED`, ...), the `clam` theme on every platform (the native macOS theme ignores most colours), Tk widgets and drop-down lists through the option database. Row tints of the page list, status colours and the JSON colours are dark-mode variants; a test checks the contrast of every text/background pair and that no other module hard-codes a colour. The faint rows in the page list are readable now.
- **Zoom in the correction window**: − / + / Fit / 100% buttons, Ctrl (Cmd) + wheel, keys `+` `-` `0` `1`, scroll bars, drag to move; the marks scale with the page, hover still works. Limits 10%-600%.
- The Run pipeline button moved into the header; the buttons of the page bar no longer get cut off in a narrow window.

## Unreleased — gui: marks on the page, run the pipeline from the window

- **Marks on the page image** (`gui_correction.py`): every automatic correction and flag of the page is drawn on the page image in the colour of its class (blue auto, red uncertain, amber watch, green human), translucent for exact positions and outline-only for estimated ones; hovering names the mark (token, correction and rule, or reason and candidates); a check box per class shows/hides it. The page image is the deskewed image the pipeline made from the TIFF; the TIFF is not changed.
- **Word boxes** (document schema 1.1): `stage2.py` keeps `words` (`text`, `bbox`, `conf`) for every OCR line, `docmodel.py` passes them on, `pageindex.line_box` turns a character range of a line into the union of the word boxes it touches (exact) or, for documents without `words`, a proportional estimate. Books processed before need stages 1-2 re-run for exact positions. The marks JSON view now has `bbox` and `exact` per fragment.
- **Run pipeline** (`gui_run.py`, `project.PipelineRun`): Project > Run pipeline… (and a button): parameters are edited in the window and saved to `project.json`, `--resume` check box with the warning and a confirmation before a run that deletes the previous result, live log, Stop (ends the whole process group), the page list reloads when the run ends.
- Fix: the page list was white on white with macOS dark mode; colours of the list are set explicitly.
- Tests: 167 passed (was 151).

## gui (stage A)

### GUI: projects, environment check, page list and page JSON (`gui.py`, design in `docs/GUI.md`)

- New `src/booktrans/gui.py` (+ `gui_dialogs.py`, `gui_correction.py`, `gui_widgets.py`), Tkinter: `python gui.py [PROJECT]`,
  `python gui.py --demo DIR`. File > New project (name, input folder with a live TIFF count, output directory, pipeline parameters,
  environment check), open/recent; the page list (page, side, TIFF, blocks, figures and per-page counts of words corrected
  automatically / uncertain / watch / decided by a human; sortable); three read-only JSON tabs per page (page model, review JSON,
  marks) with search and *Copy JSON*; Project > Pipeline command (the exact `booktrans.py` line, with a warning that a run
  without `--resume` deletes the result folder including `ocr_review.json`); the OCR correction window per page as a shell (page
  image, counts; marks and the JSON editor are stage C). The GUI changes no pipeline output; the only file it writes is `project.json`.
- New `src/booktrans/project.py`: project folder (`project.json`, `pipeline/<book>/`, `review/`: human work lives outside the folder
  `booktrans.py` deletes), parameter validation, `book_dir` (single-TIFF naming), the pipeline command, atomic JSON writes.
- New `src/booktrans/envcheck.py` (also `python envcheck.py [PROJECT]`): Python/Tk, pipeline modules, the Tesseract program (also
  outside `PATH`) and its language models (detects the fast `deu` model by size), the OCR-correction dictionaries (present, non-empty,
  plausible entry counts and headers), vocabulary and glossary files, fonts and prompts, and for a project its input folder (TIFF
  count and size, first TIFF opens, free disk space).
- New `src/booktrans/pageindex.py`: traces every `ocrfix` correction/flag offset back to page, block, line and character range by
  replaying stage 4's joining with position tracking (checked against the stored text; units that do not reproduce are marked
  unaligned), including words split by a hyphen at a line end and units that cross a page break; page rows and the three page JSON
  views.
- New `src/booktrans/gui_demo.py`: a synthetic demo project built with the real `stage4.build_units` and `ocrfix.run`.
- 71 new tests (151 in total): the replay equals `stage4.build_units` for every join type, the fragments of every demo mark spell the
  token `ocrfix` reported, project/environment logic, and window tests (skipped without tkinter or a display).
- Docs: `docs/GUI.md` (decisions, schemas, windows, stages A-F), ADR-015 ... ADR-018 (proposed), `HANDOFF.md` section 11.

## stage2-rework

### Aggressive OCR correction

- `ocrfix.py run --aggressive` / `booktrans.py --aggressive-ocr-fix`: looser decision policy (`POLICIES`): changes
  almost everything that has a candidate (cost up to 1.5, margin 0.1 or 10x frequency, 4-letter words, no name
  guard); flags only words without candidates, weak candidates, dead heats, 3-letter words and suspects. The mode
  is stored in `ocr_correction.mode`. 2 new tests (80 in total).

### OCR correction in the pipeline, LLM-assisted review (`ocrreview.py`)

- `booktrans.py` runs `ocrfix.py` after writing `document.json` (single page and book mode); the files
  (`document.corrected.json`, `ocr_corrections.json`, `ocr_review.json`) are written next to it. Skipped with a
  message when `symspellpy` or the dictionaries are missing. New options `--no-ocrfix`, `--ocr-suggest`.
- New `src/booktrans/ocrreview.py` (stage 5b), a separate script: for every open flag one model request with the
  whole unit text (flag marked `⟦ ⟧`, other flags `‹ ›`), reason, candidates and glossary names
  (`prompts/ocr_review_de.txt`); JSON answer (`replace` / `keep` / `unsure`, replacement, confidence, reason),
  validated, retried once, replacement checked against the dictionaries (unknown word: never `high`); stored as
  `llm` in `ocr_review.json`, cached. Subcommands `propose`, `show`, `accept --min-confidence`. Model options as in
  `translate.py` (LM Studio or `--provider anthropic`). `ocrfix.py run` keeps the proposals.
- `translate.py` uses `document.corrected.json` when it exists next to `document.json` (`--raw` to opt out).
- 78 tests (10 new, fake model; full loop also run against a mock OpenAI-compatible server).

### OCR correction stage (`ocrfix.py`, stage 5, before translation)

- New `src/booktrans/ocrfix.py`: checks the German text of every unit offline and corrects OCR errors
  conservatively. Known words = SymSpell `de-100k` + Hunspell `de_DE_frami` (via `spylls`) +
  `glossary/vocabulary.txt` + glossary names + compounds; old spelling (`daß`, `Thür`, `Cultur`) is accepted.
  Candidates for unknown words: OCR confusions (`Binfassung` -> `Einfassung`, `fi`/`B` -> `ß`, `O8` -> `OS`),
  edit distance, lost spaces (`nichtmehr`, `dieChorportale`, glued `z. B.in`), Hunspell suggestions (flag only).
  A change is applied only when its cost is low and it clearly beats the runner-up; short words and possible
  names are flagged instead. Known-but-suspicious words (`Fin` for `Ein`) are flagged, never changed.
- Output: `document.corrected.json` (units keep `text_raw`, get `text` and `ocr_corrections`; `translate.py`
  reads `text`, so it just works on the corrected file), `ocr_corrections.json` (every change),
  `ocr_review.json` (flags with candidates and context; fill `resolution`, rerun; decisions persist).
- `python ocrfix.py fetch` downloads the dictionaries into `dictionaries/` (git-ignored).
- 16 tests with a synthetic lexicon (`tests/test_ocrfix.py`); `docs/OCR_CORRECTION.md`.

### Documentation

- OCR with `tessdata_best` `deu` documented as the recommended model (HANDOFF section 2): clearly better
  than the fast model on 600 DPI input (heading, capitals, glued words).

### Anthropic API provider and token accounting

- `translate.py --provider anthropic` (Messages API, `$ANTHROPIC_API_KEY`, default model `claude-sonnet-5-5`),
  retries on 429/5xx/529, API error messages shown, per-run token totals (stored as `usage` in
  `translations.json`), optional cost (`--price-in`, `--price-out`), token estimate in `--dry-run`.
  Tested against a mock server only (53 tests).

### Fixes after the first real run (LM Studio, Gemma 4 12B)

- Paragraph detection: a line that starts in lower case after a line that does not end a sentence can
  no longer start a paragraph (a word lost in OCR made the line before it look short, so "geklaert."
  became a unit of its own and the translation was cut mid-sentence). New test.
- `translate.py`: the digit check converts Roman numerals and superscript footnote marks
  ("13." = "XIII", "1" = "¹") before comparing; empty answers are never cached.

### Translation script

- Per-request diagnostics (time, token counts, tok/s, finish reason, hidden reasoning, why an answer was empty).

- `src/booktrans/translate.py`: one request per unit to an OpenAI-compatible endpoint (LM Studio), with
  the glossary block of the matching entries, rules (`prompts/translate_rules_pl.txt`), the kind of text and
  the previous sentence as context; answer cleaning; checks (glossary terms, length ratio, digits) with up to
  two retries; cache (`<output>.cache.json`); `--dry-run`, `--only`, `--model`, `--endpoint`.
  Tested with a mock HTTP server (5 tests, 48 in total); not yet run against a real model.

### Glossary

- `src/booktrans/glossary.py` and `glossary/terms.csv`: German -> Polish place names and terms. Lookup
  before translation (normalised, compound- and OCR-tolerant matching), `prompt_block`, post-translation
  `check` (inflected forms accepted), `import-places` for a `german,polish` CSV (duplicates dropped,
  names with several Polish forms marked `ambiguous`), `match` and `candidates` reports. 6 new tests (43).
  On the sample book `check` flagged a caption translated more briefly than the glossary term.

### Batch mode (books)

- `booktrans.py` takes a folder of TIFFs or several files and writes one book folder: stages 1-3 per
  spread in `stages/<tiff>/`, stage 4 once over all spreads (paragraphs cut at a spread boundary become
  one unit), one `document.json` with consecutive page numbers and unique block ids.
  Options `--name`, `--resume`, `--separate`.
- `docmodel.build_document(book=True)`; `render.py` writes `page_NNN_X.png` and per-page
  `compare_page_NNN.png` for books (`compare.png` up to 4 pages).
- `examples/book_0001-0002.pl.json`: both sample spreads as one book. 2 new tests (37).
- Docs: glossary design (lookup, not RAG) in `docs/TRANSLATION.md`.

### Documentation

- New `docs/HANDOFF.md` (start here), `docs/TRANSLATION.md` (translation service contract), `docs/RENDERING.md`.
  README, DEVELOPMENT, PIPELINE, ARCHITECTURE, DATA_MODEL (translations JSON, render report, scale fields) and
  DECISIONS (ADR-008 to ADR-013) updated.

### Font fitting (render)

- Letter-spacing is fitted per block (`--tracking auto`, default): the translation fills the
  original line widths; capped at 0.12 em, size at most 4 % above the glyph-height size.
  0001: body 49 -> 54 lines (original 56), with 0.08 em tracking.
- New options `--tracking EM`, `--size-scale`, `--word-space`; `booktrans.py` passes
  `--font/--bold-font/--italic-font` and these to the renderer. `--tracking 0` = previous look.
- `report.json` gains `tracking_em` and `lines_original`.
- Fixed frames (captions, headings) no longer widen into a neighbouring block on the same
  rows and no longer overflow their width: tracking, then size, is reduced until every line fits
  (fixes side-by-side captions colliding on 0002).
- `examples/0002.pl.json`: translation of the second sample spread (joins the sentence cut at the end of 0001).

### OCR crops and Stage 1 clean-up

- New `src/booktrans/imgutil.py` with `crop_for_ocr`: OCR crops now include
  10 px of real context and are surrounded by 24 px of paper-coloured padding.
  Bare crops made Tesseract drop or misread line-initial letters.
- Stage 1: the hard-coded 65 px ink-ignore margin is now side-aware (65 px on the
  outer edge, 10 px at the gutter). On the right-hand page the text starts only
  ~60 px from the gutter, so the old margin clipped the first letters of lines
  (`hen`, `var`, `ceit`, `lelt`, `ischen`, `ondern`, and a lost first word).
- Stage 1: removed unused `ocr_lines` / `merge_lines_into_regions` and a leftover
  `y1 if False else y` expression.
- Sample result (`0001.tif`, page 2): 12 of 40 OCR lines changed, the large
  majority of them line-initial fixes.

### Per-page deskew (skew + shear)

- New `src/booktrans/deskew.py`. Each page is corrected on its own right after the
  spread is split, before any analysis. Two numbers are estimated per page: the
  text-baseline slope and the column-edge slope (from full-width justified
  lines), and one small affine map makes baselines horizontal and edges vertical.
  A pure rotation was not enough: on the left page of `0001.tif` the baselines
  slope 0.45 deg while the column edges are already vertical, so rotating alone
  tilted the edges by the same amount. Pages with fewer than 8 full-width lines
  fall back to rotation; pages with fewer than 6 text lines are left untouched.
- Measured on the sample spreads (baseline / edge tilt before correction):
  0001 L 0.45 / 0.00 deg, 0001 R 1.01 / -0.94, 0002 L 0.75 / 0.01, 0002 R 0.94 / -1.30.
  After correction all residuals are < 0.05 deg; right-page column-edge drift fell
  from about -16 and -24 px per 1000 px to under 1 px.
- Stage 1 saves the deskewed page (`page_image`) and records `skew_deg` and a
  `deskew` block (angles, edge model, source-to-destination matrix) per page.
  Stages 2 and 3 now analyse those saved pixels; all JSON coordinates refer to
  them. Debug overlays are drawn on the deskewed spread.
- OCR text accuracy is roughly unchanged by deskew at the current scan resolution
  (some line-initial and word fixes, some new digit confusions such as 3/5); the
  gain is geometric and matters for paragraph detection and reconstruction.
- Tests: `tests/test_deskew.py` (synthetic page with known skew/shear),
  `tests/conftest.py` puts the stage directory on the path; `test_stage3.py`
  imports `stage3` directly.

### Illustration and caption model

- New `src/booktrans/illustrations.py`: illustrations are now detected *before*
  text OCR, from geometry alone. Photographs/halftones use the existing tonal
  contour detector; line drawings are "everything that is not part of a text
  line" (a text line = a row of glyph-sized pieces; leftover ink that forms a
  sizeable cluster is a figure; nearby pieces merge into one figure).
- Stage 1 masks illustration boxes (padded per detector) out of text-region
  detection, so drawing fragments no longer become text regions. Overlapping
  coarse text boxes are merged before OCR.
- Stage 2 OCRs from a copy of the page with illustrations painted over (crop
  context used to pull neighbouring drawing edges in as junk "captions").
- Captions are found by geometry (small text beside or below a figure, plus
  continuation lines), OCR lines are split at wide horizontal gaps (side-by-side
  captions), low-confidence symbol-only tokens are dropped, and captions are
  grouped per column. The old "caption band to the right of the image" hack is gone.
- Body glyph size is estimated from running text only (captions can outnumber
  body lines on a drawing page).
- Stage 2 removes duplicate OCR lines (IoU) and each line belongs to exactly one
  coarse text box.
- Stage 2 `--ocr-scale` (default 2.0) upscales crops before OCR. Measured on lines
  with known text: small captions improve clearly (e.g. `41 BARZDORF` 0.91 -> 1.00,
  caption 37 0.89 -> 0.96 similarity), body text is unchanged; 3-4x is no better.
- Stage 3: the "large region with low OCR confidence" illustration fallback is
  removed (it swallowed the captions under a drawing group). Caption lines are
  `content_context: caption`, `translation_status: translate`, with an
  `associated_illustration_id`; geometry alone never excludes them.
- Sample result: `0002.tif` page 1 went from one detected illustration plus about
  eight junk "text" regions (`ä faf`, `{ LEA l" A`, ...) sent to translation, to six
  illustrations (main plate + five profile drawings), zero junk regions and seven
  separate two-line captions, plus the two plate captions 38/39.
- Tests: `tests/test_illustrations.py` (synthetic pages); `test_stage3.py` updated.

### Paragraph detection (page-level)

- Paragraphs are now built per text *column of the whole page*, not per coarse
  Stage 1 box (box edges cut paragraphs at arbitrary places). The visual
  "horizontal ink band" heuristic and the footnote-marker split are removed.
- Break evidence, first match wins: a line that stops short of the column's right
  edge (threshold max(8 px, 5 x std of full-line shortfall); after deskew full
  lines are within ~3 px and real paragraph ends are >= 19 px short), a
  first-line indent, extra line spacing. A line ending in a hyphen never ends a
  paragraph. Each line records `paragraph_break` and `paragraph_break_reason`.
- Sample result: paragraph counts 3 / 4 / 3 / 4 on the four sample pages (page 51
  has four paragraphs; an earlier note claiming five was wrong), no cuts inside
  hyphenated words. Stage 2 schema_version is now 0.3.0.
- Tests: `tests/test_paragraphs.py`.

### Cross-page links and translation units (Stage 4)

- New `src/booktrans/stage4.py`: reads Stage 3 JSONs in book order and links the
  last body paragraph of a page to the first of the next (also across spreads)
  when the first ends in a hyphen or lacks sentence-final punctuation and the
  second starts lower-case. Sets `continues_from` / `continues_to`.
- Dehyphenation: `Spitz-`+`bogen` -> `Spitzbogen`; upper-case continuation keeps
  the hyphen; `Werk-`+`und Form-` keeps the hyphen with a space. Every hyphen join
  is recorded in `joins`. Output `units.json` (one unit per paragraph chain or caption).
- Sample result: three cross-page chains found, matching the ones identified by
  hand (`Werk- und Form-`/`steinen`, `(Niederschlesien`/`und die tschechoslowakische
  Republik)` across the spread boundary, `Spitz-`/`bogen`).
- Tests: `tests/test_stage4.py`.

### Documentation

- Corrected the DPI claim (effective ~135 DPI), described the new detectors,
  paragraph rule and limitations; data model additions; README lists
  hand-installed modules and MacPorts `tesseract` / `tesseract-deu`.

### Translation of the first spread and page assembly (`render.py`)

- `prompts/translate_pl.txt` (the translation prompt) and `examples/0001.pl.json`:
  Polish translation of the ten units of `0001.tif` (post-1945 place names:
  Byczyna, Głuchołazy, Domaszkowice, Pakosławice, Korfantów, Górny/Dolny Śląsk;
  obvious OCR slips were corrected before translating, listed in the file's notes).
- New `src/booktrans/render.py`: rebuilds pages from `document.json` + translations.
  Clean paper canvas (or `--background scan`: scan with text blocks wiped and filled
  with the local paper tone), figures and page furniture pasted back, text typeset by
  optimum-fit line breaking with justification, Polish hyphenation (optional `pyphen`),
  no line ending in a one-letter word, original line pitch and anchoring.
  Body paragraphs flow through the page columns and over page breaks (a shorter
  translation leaves space at the end instead of gaps inside the page); headings,
  captions, bylines and footnotes keep their own frames; capitals are letter-spaced up
  to the original line width. Font size comes from the original line widths (same
  typographic colour) within 15 % of the size implied by the glyph height; if the
  text needs more lines than the page has, the size shrinks up to 10 %, then overflows
  and a warning is reported. Units without translation keep their original pixels.
- Default font Crimson Text (SIL OFL) bundled in `fonts/`.
- New `src/booktrans/marks.py`: page numbers, printer's marks and horizontal rules
  (including faint hairlines such as the footnote rule) are detected and stored as
  `graphic` blocks with image crops in `document.json`, pasted back by the renderer.
- Wrapper: `--translations FILE` also runs the page assembly.
- Result on `0001.tif`: both pages reproduce the original layout (photo, caption,
  byline, heading, justified body, footnote with rule, page number); the Polish body
  needs 49 lines where the German set 56, so page 2 ends 7 lines early. The paragraph
  cut at the spread boundary (`(Dolny Śląsk`) needs the next spread.
- Tests: `tests/test_render.py`, `tests/test_marks.py`.

### Progress and debug output

- New `src/booktrans/log.py`: timestamped progress lines on stderr (one shared clock
  for all stages). Every stage reports what it is doing: scale estimate, deskew
  angles, illustrations and text regions found, OCR progress per region, line
  counts by type, regions built, classification counts, paragraph links, units.
- Wrapper prints stage headers (`=== stage 2/4 ... ===`) and a final summary;
  `-v` / `--verbose` also lists every detected region and every OCR line with its
  confidence. Stage stdout JSON summaries are shown only when a stage fails.

### High-resolution scans, crops and single pages

- Scale is measured from the text, not the page height: `src/booktrans/scale.py`
  closes ink horizontally into line blobs and takes the dominant vertical distance
  between consecutive lines (the body line pitch; ~23.4 px on the sample scans).
  `f = pitch / 23.3`, scans below 1.25 are used as they are. Measured: samples
  23.4 px (f = 1), the samples upscaled 5x 116.5 px (f = 5.0), a real 600 DPI crop
  113-116 px (f = 4.87). Sizing by page height (my first version) was wrong for
  crops: text came out twice too big and the body text was detected as a drawing.
- A scan with f > 1 is analysed on an area-averaged working copy (all thresholds
  are pixel values tuned at the sample size); the same split and affine deskew are
  applied to the full-resolution page (`page_NN_X_full.png`; `scale` and
  `scale_info` in the JSON). `--scale auto|N` on Stage 1 and the wrapper.
- Stage 2 OCRs crops cut from the full-resolution pixels, resized so `--ocr-scale`
  keeps its meaning (OCR px per working px; default 2). CLAHE is applied only to
  the soft native-size path (it distorted thin small caps on real high-res pixels).
  Boxes and glyph heights stay in working px. Figures are cropped from the
  full-resolution page; `document.json` pages carry `scale` and `image_full`.
- `--layout spread|page|crop` (Stage 1 and wrapper). `page` keeps the 65 px edge
  margins on all sides, `crop` uses 10 px (a crop has no physical book edge), so
  a photo or text cut by the crop edge is still found. The spread default is unchanged.
- Photo mask padding below a photo reduced from 10 to 4 px: a caption sits only
  ~6 working px under a photo at this scale and the old pad painted over the top
  of its capitals. Native sample results are identical (all four pages, same lines
  and illustrations).
- Real 600 DPI crop (photo, caption, two paragraphs; 12 lines): 12/12 lines
  match a manual transcription exactly, 1 figure, 2 paragraphs, caption linked.
  The same crop downscaled to ~135 DPI and run natively also gives 12/12, so on
  clean body text and this caption full-resolution OCR gives no measurable gain;
  the gain is the full-resolution figure crops, and possibly on harder text (digits,
  tiny captions, drawing labels), which this crop does not contain.
- Still open: a synthetic 5x upscale of `0002.tif` splits the main drawing plate
  into several pieces (its gaps sit at the 40 px merge limit); not seen on real
  data yet, needs a real hi-res drawing page.
- Tests: `tests/test_scale.py`; full-resolution figure crop test in `tests/test_docmodel.py`.

### One-command wrapper and nested document model

- New `src/booktrans/booktrans.py`: runs stages 1-4 on a TIFF and writes
  `<out>/<tiff name>/` with `document.json`, `pages/`, `figures/`, `debug/` and
  `stages/` (raw stage JSON).
- New `src/booktrans/docmodel.py` builds `document.json` (schema 1.0): per page
  layout (size, paper colour, text/content area, column edges, default
  alignment), reading-ordered blocks (text: role, OCR text, unit id, continuation
  links, typography = glyph height, relative size, line pitch, alignment,
  first-line indent, last-line shortfall, gap above; lines with boxes and
  confidence; figures: cropped file, detector, caption block ids), plus the
  translation units.
- Not included yet: page numbers/printer marks, curvature correction.
- Tests: `tests/test_docmodel.py`.

## 2026-11-11 — Documentation baseline and project consolidation

- Created a persistent project tree and initial architecture/data-model/pipeline/decision/status documentation.
- Consolidated the current Stage 1 and Stage 2 prototype scripts into `src/booktrans/`.
- Added representative Stage 2.1 JSON and diagnostic outputs for both supplied sample spreads.
- Documented known limitations and the next development target.

## Earlier prototype work (before repository baseline)

- Stage 1: TIFF input, open-spread splitting, coarse text/image segmentation and OCR.
- Stage 2: OCR-line geometry, initial typography/semantic candidates and diagnostic overlays.
- Stage 2.1 experiments: improved gutter estimate and paragraph-boundary inference using visual horizontal ink bands.

## 2026-11-11 — Stage 3 classification and association

- Added `src/booktrans/stage3.py`.
- Added explicit illustration objects and OCR-line context/translation status.
- Illustration-associated OCR is preserved but excluded from translation and
  reconstruction.
- Added a conservative fallback for large Stage 1 regions with very low OCR
  confidence, covering the supplied technical-drawing stress case.
- Added Stage 3 diagnostic overlay generation.
- Updated data model, pipeline and development documentation.
