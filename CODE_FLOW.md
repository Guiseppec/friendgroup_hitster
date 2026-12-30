# Code flow and repository contents

## Flow

```mermaid
flowchart TD
    A[data.csv copied from data.template.csv] --> B[csv_to_json.py]
    B -->|parse dates/types; verify and normalize song links; reuse IDs by input| C[cards.json]
    C --> D{main.py command}
    D -->|serve| E[create_links.py loads cards]
    E --> F[Local HTTP server serves each clue page]
    F --> G[Spotify or YouTube embed; reveal clue button]
    D -->|pdf| H[create_links.py loads cards]
    H --> I[create_cards.py draws QR and answer panels]
    I --> J[cards.pdf]
    D -->|qrs| K[create_links.py loads cards]
    K --> L[create_cards.py writes standalone QR SVGs]
```

`main.py` is the command-line entry point. Its `serve`, `pdf`, and `qrs`
commands all read the same `cards.json`; the pages do not need to be generated
as separate HTML files. The server must be running while players scan cards.

The CSV converter checks song links online when converting: Spotify tracks are
verified using Spotify's oEmbed metadata, and YouTube links are verified using
YouTube's oEmbed metadata. YouTube videos remain YouTube embeds; no automatic
Spotify matching is attempted. Keep the same input URL in the CSV to retain a
card's existing numeric ID when regenerating `cards.json`. An optional `id`
CSV column can be used to keep an ID when the input URL itself must change.

To print cards with a palette, provide 5-10 `#RRGGBB` values; the assignment is
balanced, deterministic, and follows card ID order:

```powershell
python main.py pdf cards.json --colors "#e9c46a" "#f4a261" "#e76f51" "#2a9d8f" "#264653"
```

## Suggested GitHub files

Include `main.py`, `csv_to_json.py`, `create_links.py`, `create_cards.py`,
`data.template.csv`, `environment.yaml`, `.gitignore`, this flow overview, and
the `tests/` directory. Do not publish `data.csv` or generated `cards.json`;
they contain friends' submitted content. Generated PDFs, QR codes, and the old
one-off song batch files are also not required for running the project.
