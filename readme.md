# Custom Friend Group Hitster
made by: Gijs Lagerweij
last updated: 23-12-2026

step 1: ask your friends to fill out experiences, songs, milestones, anecdotes, quotes, anything with a date attached to it. 
step 2: enter their answers in `data.csv`, then run `python csv_to_json.py`
step 3: create the links (htmls)
step 4: run the PDF command to generate the cards and print them
step 5: play the game!

Each card record has a unique positive-integer `id`, a `date` in `YYYY-MM` format,
an `input_type` (`quote`, `milestone`, `anecdote`, or `song`), the submitted
`input`, and a `clue`. For songs, use the Spotify (or other supported) link as
the input and put the artist and title in the clue.

The converter expects a pipe-delimited CSV with the header
`date|input_type|input|clue`. Dates may use `YYYY-MM` or a Dutch month and year
(such as `juni 2024`, `mrt. 1998`, or `juni '24`). Two-digit years use the
50-year split: `00`-`49` map to 2000-2049, and `50`-`99` to 1950-1999. It
assigns sequential numeric IDs and writes `cards.json`, which can be passed
directly to the PDF and server commands. Optional paths can be supplied as
`python csv_to_json.py input.csv output.json`.

The phone-friendly setup serves the pages from the game laptop over your
private Wi-Fi. Keep the laptop and phones on the same network and leave the
local server running while playing; the QR codes will point to the laptop's
network address rather than to a `file://` path.

To try the clue pages, run `python main.py serve cards.example.json`. The
terminal prints a URL for every card. Open one of those URLs on a phone
connected to the same Wi-Fi. If automatic address detection fails, pass the
laptop's Wi-Fi IPv4 address with `--lan-ip`, for example:
`python main.py serve cards.json --lan-ip 192.168.1.23`.

The clue page shows the submitted input and hides the clue until the player
clicks **Reveal hint** or presses **H** or **R**. Spotify track, album,
playlist, episode, and show links are embedded when recognized; listening
requires an internet connection and Spotify may require a user account.

Generate one vector QR code per card with
`python main.py qrs cards.json --output-dir qr-codes`. These SVG files encode
the same local Wi-Fi URLs printed by the `serve` command. Use the same port
and laptop address for both commands; the QR code cannot make a phone reach a
laptop that is blocked by Wi-Fi isolation or firewall settings.

Create the printable PDF with
`python main.py pdf cards.json --columns 3 --output cards-3-across.pdf` or
`python main.py pdf cards.json --columns 4 --output cards-4-across.pdf`.
Both layouts use three card rows: three across fits 9 cards per A4 page, while
four across fits 12. The back shows the date and `Type: clue`; the text is
rotated so it reads upright after folding. Print single-sided at 100%, cut
around each card, then fold on the center guide with cardboard between the
panels. The PDF uses the same default port and detected Wi-Fi address as the
server; pass matching `--port` and `--lan-ip` values if you use custom
settings.
