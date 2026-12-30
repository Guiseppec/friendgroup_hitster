import argparse

from create_cards import create_printable_pdf, generate_qr_codes
from create_links import create_card_server, get_lan_ip, load_cards


def _valid_port(value: str) -> int:
    try:
        port = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("port must be an integer") from error
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return port


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate game cards and serve clue pages on your Wi-Fi."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    serve_parser = subparsers.add_parser("serve", help="serve the clue pages")
    serve_parser.add_argument("json_file", help="path to the cards JSON file")
    serve_parser.add_argument("--port", type=_valid_port, default=8000)
    serve_parser.add_argument(
        "--lan-ip",
        help="laptop IPv4 address to print in the phone links (detected automatically if omitted)",
    )

    qr_parser = subparsers.add_parser("qrs", help="generate one SVG QR code per card")
    qr_parser.add_argument("json_file", help="path to the cards JSON file")
    qr_parser.add_argument("--port", type=_valid_port, default=8000)
    qr_parser.add_argument(
        "--lan-ip",
        help="laptop IPv4 address to encode (detected automatically if omitted)",
    )
    qr_parser.add_argument("--output-dir", default="qr-codes")

    pdf_parser = subparsers.add_parser("pdf", help="create the printable A4 card PDF")
    pdf_parser.add_argument("json_file", help="path to the cards JSON file")
    pdf_parser.add_argument("--output", default="cards.pdf")
    pdf_parser.add_argument(
        "--columns", type=int, choices=(3, 4), default=3,
        help="cards across the page (3 = 12 cards/page; 4 = 16 cards/page)",
    )
    pdf_parser.add_argument(
        "--colors",
        nargs="+",
        metavar="#RRGGBB",
        help="optional palette of 5-10 hex colors assigned deterministically to cards",
    )
    pdf_parser.add_argument("--port", type=_valid_port, default=8000)
    pdf_parser.add_argument(
        "--lan-ip",
        help="laptop IPv4 address to encode (detected automatically if omitted)",
    )

    arguments = parser.parse_args()

    if arguments.command == "serve":
        cards = load_cards(arguments.json_file)
        lan_ip = arguments.lan_ip or get_lan_ip()
        server = create_card_server(cards, port=arguments.port)
        print("Clue pages are ready. Keep this window open while playing.")
        print("Connect phones to the same Wi-Fi and scan a card's QR code.")
        for card in cards:
            print(f"{card.id}: http://{lan_ip}:{server.server_port}/cards/{card.id}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nStopping the local clue server.")
        finally:
            server.server_close()
    elif arguments.command == "qrs":
        cards = load_cards(arguments.json_file)
        lan_ip = arguments.lan_ip or get_lan_ip()
        base_url = f"http://{lan_ip}:{arguments.port}"
        paths = generate_qr_codes(cards, base_url, arguments.output_dir)
        print(f"Generated {len(paths)} QR codes in {arguments.output_dir}:")
        for card_id, path in paths.items():
            print(f"Card {card_id}: {path} -> {base_url}/cards/{card_id}")
    elif arguments.command == "pdf":
        cards = load_cards(arguments.json_file)
        lan_ip = arguments.lan_ip or get_lan_ip()
        base_url = f"http://{lan_ip}:{arguments.port}"
        page_count = create_printable_pdf(
            cards,
            base_url,
            arguments.output,
            columns=arguments.columns,
            color_palette=arguments.colors,
        )
        print(
            f"Created {arguments.output} with {len(cards)} cards "
            f"across {page_count} A4 page(s) ({arguments.columns} across)."
        )


if __name__ == "__main__":
    main()