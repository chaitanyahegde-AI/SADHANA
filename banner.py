"""Big SADHANA banner shown when the shop starts (START_SADHANA.bat / start.sh).
Plain Python, no packages needed."""
import os
import sys

# Block letters, 6 rows each.
LETTERS = {
    "S": ["███████╗", "██╔════╝", "███████╗", "╚════██║", "███████║", "╚══════╝"],
    "A": [" █████╗ ", "██╔══██╗", "███████║", "██╔══██║", "██║  ██║", "╚═╝  ╚═╝"],
    "D": ["██████╗ ", "██╔══██╗", "██║  ██║", "██║  ██║", "██████╔╝", "╚═════╝ "],
    "H": ["██╗  ██╗", "██║  ██║", "███████║", "██╔══██║", "██║  ██║", "╚═╝  ╚═╝"],
    "N": ["███╗   ██╗", "████╗  ██║", "██╔██╗ ██║", "██║╚██╗██║", "██║ ╚████║", "╚═╝  ╚═══╝"],
}
# Light gold at the top to deep amber at the bottom, like honey in a bottle.
HONEY = [(255, 221, 120), (252, 200, 80), (244, 178, 52), (228, 152, 34), (204, 126, 22), (168, 98, 14)]


def main():
    if os.name == "nt":
        os.system("")  # switches on colours in the Windows console
    colour = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    rows = ["".join(LETTERS[c][i] for c in "SADHANA") for i in range(6)]
    width = len(rows[0])
    tagline = "Raw honey & kokum from the Malnad hills"
    try:
        print()
        for row, (r, g, b) in zip(rows, HONEY):
            print(f"  \033[1;38;2;{r};{g};{b}m{row}\033[0m" if colour else f"  {row}")
        line = f"  {tagline.center(width)}"
        print(f"\033[3;38;2;232;206;160m{line}\033[0m" if colour else line)
        print("  " + "─" * width)
        print()
    except UnicodeEncodeError:  # a console that cannot draw the block letters
        print("\n   S  A  D  H  A  N  A\n   " + tagline + "\n")


if __name__ == "__main__":
    main()
