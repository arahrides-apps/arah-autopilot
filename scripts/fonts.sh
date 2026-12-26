#!/usr/bin/env bash
# The fonts the Reel style uses (free Google Fonts, OFL licence), so captions look the same on GitHub's computer as in the style sheet.
mkdir -p ~/.local/share/fonts && cd ~/.local/share/fonts || exit 0
for f in ofl/poppins/Poppins-Bold.ttf ofl/poppins/Poppins-ExtraBold.ttf ofl/poppins/Poppins-BoldItalic.ttf \
         "ofl/playfairdisplay/PlayfairDisplay-Italic%5Bwght%5D.ttf" "ofl/playfairdisplay/PlayfairDisplay%5Bwght%5D.ttf" \
         ofl/anton/Anton-Regular.ttf "ofl/caveat/Caveat%5Bwght%5D.ttf" ofl/pressstart2p/PressStart2P-Regular.ttf; do
  name=$(basename "$f" | sed 's/%5B/[/; s/%5D/]/')
  [ -s "$name" ] || curl -fsSL --retry 2 -o "$name" "https://raw.githubusercontent.com/google/fonts/main/$f" || rm -f "$name"
done
fc-cache -f >/dev/null 2>&1 || true
fc-list | grep -ciE "poppins|playfair|anton|caveat|press start" | xargs echo "style fonts installed:"
exit 0
