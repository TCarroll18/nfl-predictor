"""The styles around every page: the green header, the links, the phone tabs and the home page.

light-dark() follows the light or dark mode that Streamlit is showing. The header is as wide as the
window, with a plain background color, because Safari once left out a fancier one. Its side padding
puts its words back in line with the page, and .stMain hides any extra width.
"""

LAYOUT = """
<style>
.stApp { --green: #0E3B2C; --yellow: #FFD23F; --ink: light-dark(#14211B, #EEF4F0);
  --soft: light-dark(#4A5850, #A9BAB0); --card: light-dark(#FFFFFF, #13241C);
  --edge: light-dark(#D3DCD6, #2C4338); --page: light-dark(#F1F4F1, #0A1510); }
.stMainBlockContainer { padding: 0 1rem 2.5rem; max-width: 1200px; }
.stMainBlockContainer h1 { font-size: 44px; line-height: 1; padding: 0; letter-spacing: 0; }
.stMainBlockContainer h3 { font-size: 30px; line-height: 1.1; padding: 12px 0 6px; }
.stMainBlockContainer [data-testid="stHeading"] [data-testid="stMarkdownContainer"] { margin-bottom: 0; }
/* The first thing on a page is the phone tabs, which take no room. */
.stMainBlockContainer > .stVerticalBlock > :has(> .st-key-tabs) { position: absolute; }
.sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
.stMain a:focus-visible, .stMain button:focus-visible { outline: 3px solid light-dark(#0E3B2C, #FFD23F); outline-offset: 2px; }
/* Streamlit's own menu sits outside the part that scrolls, so it would stay on top of the words. This
   ties it to the page's scrolling, so it leaves with the green header. A browser too old for that keeps
   it in the corner. Its icons can't be recolored, so its buttons look like small cards. */
.stApp { timeline-scope: --page; }
.stMain { scroll-timeline: --page block; }
@supports (animation-timeline: --page) {
  .stAppHeader { animation: leave linear both; animation-timeline: --page; animation-range: 0px 100px; }
}
@keyframes leave { to { transform: translateY(-100px); visibility: hidden; } }
.stAppHeader { background: transparent !important; position: absolute; }
.stAppHeader button, .stAppHeader [data-testid="stStatusWidget"] { background: var(--card) !important;
  color: var(--ink) !important; border-radius: 8px; }
.stAppHeader button *, .stAppHeader [data-testid="stStatusWidget"] * { color: var(--ink) !important; }
/* Its empty space would block clicks on our own links. */
.stAppHeader, .stAppHeader * { pointer-events: none; }
.stAppHeader button, .stAppHeader button *, .stAppHeader a, .stAppHeader a * { pointer-events: auto; }

/* Our page links */
/* Only the color on hover: a size here would beat the buttons' own, and shrink them under the mouse. */
.stPageLink a { background: none; padding: 0; }
.stPageLink a:hover { background: none; }
.stPageLink a p { font-size: 16px; font-weight: 600; }

/* The green header */
.stMain { overflow-x: hidden; }
.st-key-header, .st-key-hero { --side: calc(50vw - 50%); color: #FFFFFF; position: relative; box-sizing: border-box;
  width: 100vw !important; max-width: none !important; margin: 0 calc(50% - 50vw); padding: 22px var(--side) 26px;
  background-color: #0E3B2C; }
.st-key-header h1, .st-key-hero h1 { color: #FFFFFF; }
.st-key-header .subtitle, .st-key-hero .subtitle { margin: 0; padding-top: 8px; color: #FFFFFF; font-size: 17px; font-weight: 500; }
.st-key-header a:focus-visible, .st-key-hero a:focus-visible { outline-color: var(--yellow); }
.st-key-top_links { flex-wrap: wrap; gap: 6px 28px; padding: 0 220px 26px 0; }
.st-key-top_links a p { color: #FFFFFF; }
.st-key-top_links a:hover p { text-decoration: underline; text-underline-offset: 4px; }
[class*="st-key-top_"][class*="_here"] a p { color: var(--yellow); }
.st-key-back { display: none; }
.st-key-back a p { color: #FFFFFF; }
.st-key-back a [data-testid="stIconMaterial"] { color: var(--yellow); }

/* The phone tabs */
.st-key-tabs { display: none; position: fixed; left: 0; right: 0; bottom: 0; z-index: 1000; width: 100% !important;
  background: var(--card); border-top: 1px solid var(--edge);
  padding: 0 4px calc(4px + env(safe-area-inset-bottom)); }
.st-key-tabs > * { flex: 1 1 0 !important; min-width: 0; }
.st-key-tabs a { flex-direction: column; align-items: center; justify-content: center; gap: 1px; padding: 10px 0 4px; }
.st-key-tabs .stVerticalBlock { gap: 0; }
.st-key-tabs a p { font-size: 13px; font-weight: 600; color: var(--soft); text-align: center; }
.st-key-tabs a > span:has([data-testid="stIconMaterial"]), [class*="st-key-tile_"] a > span:has([data-testid="stIconMaterial"]) {
  width: auto; height: auto; line-height: 1; }
.st-key-tabs a [data-testid="stIconMaterial"] { line-height: 1; font-size: 25px; color: var(--soft); }
.st-key-tabs [class*="_here"] a p, .st-key-tabs [class*="_here"] a [data-testid="stIconMaterial"] {
  color: light-dark(#0E3B2C, #FFD23F); }
.st-key-tabs [class*="_here"] { box-shadow: inset 0 3px 0 light-dark(#0E3B2C, #FFD23F); }
.st-key-tabs [class*="_here"] a p { font-weight: 700; }

/* Buttons and filters */
.stButtonGroup button { background: var(--card); font-weight: 600; }
.stButtonGroup button p { font-weight: 600; }
.stButtonGroup button[aria-checked="true"], .stButtonGroup button[aria-pressed="true"] {
  background: light-dark(#0E3B2C, #FFD23F) !important; border-color: light-dark(#0E3B2C, #FFD23F) !important; }
.stButtonGroup button[aria-checked="true"] p, .stButtonGroup button[aria-pressed="true"] p { color: light-dark(#FFFFFF, #14211B); }
.st-key-stars button { border-radius: 10px; }
.stButton button { background: var(--card); }

/* Home */
.st-key-hero { padding-bottom: 60px; background-image: repeating-linear-gradient(90deg, #0E3B2C 0 118px, #35604D 118px 120px,
  #134635 120px 238px, #35604D 238px 240px); }
.st-key-hero h1 { font-size: 88px; line-height: .95; max-width: 420px; }
.st-key-hero .subtitle { font-size: 21px; line-height: 1.4; max-width: 330px; padding: 16px 0 24px; }
.st-key-hero_buttons { gap: 14px; }
.st-key-hero_buttons a { padding: 12px 22px; border-radius: 10px; border: 2px solid var(--yellow); min-height: 50px; }
.st-key-hero_buttons a p { font-size: 17px; font-weight: 700; color: #FFFFFF; }
.st-key-button_games a, .st-key-button_games a:hover { background: var(--yellow); }
.st-key-button_games a p { color: #14211B; }
.st-key-button_how a { border-color: #FFFFFF; }
.next-game { background: var(--card); color: var(--ink); border-radius: 16px; padding: 24px 28px 26px;
  box-shadow: 0 8px 24px rgba(0, 0, 0, .14); font-size: 16px; font-weight: 600; }
.next-game p { margin: 0; font-size: inherit; font-weight: 600; }
.next-game .soft { color: var(--soft); }
.next-game .teams { margin-top: 12px; font-size: 17px; }
.next-game .ends { display: flex; justify-content: space-between; gap: 4px 12px; flex-wrap: wrap; }
.next-game .winner { align-items: baseline; flex-wrap: nowrap; }
.next-game .winner strong { font: 800 56px/1.05 "Barlow Condensed", sans-serif; }
.next-game .winner .chance { font-size: 80px; color: light-dark(#0E3B2C, #FFD23F); }
.next-game .chance-bar { height: 11px; border-radius: 6px; background: light-dark(#BFCBC4, #35503F); overflow: hidden; margin: 8px 0 16px; }
.next-game .chance-bar span { display: block; height: 100%; background: light-dark(#0E3B2C, #FFD23F);
  border-right: 3px solid var(--card); }
.next-game .unsure { color: light-dark(#8a3b00, #ffc38a); margin-top: 8px; }
.st-key-tiles { display: grid; grid-template-columns: 1fr 1fr 1.35fr; gap: 20px; margin-top: 20px; }
.st-key-tiles > * { height: 100%; }
.st-key-tile_games, .st-key-tile_props { border-radius: 16px; padding: 24px; min-height: 210px; position: relative; height: 100%; justify-content: flex-end; }
.st-key-tile_games { background: var(--yellow); color: #14211B; }
.st-key-tile_props { background: light-dark(#0E3B2C, #17503C); color: #FFFFFF; }
[class*="st-key-tile_"] a { position: static; }
[class*="st-key-tile_"] a > span:has([data-testid="stIconMaterial"]) { position: absolute; top: 24px; left: 22px; }
[class*="st-key-tile_"] a p { font-size: 25px; font-weight: 700; line-height: 1.15; white-space: normal; }
[class*="st-key-tile_"] a [data-testid="stIconMaterial"] { font-size: 40px; line-height: 1; margin: 0; }
[class*="st-key-tile_"] .stElementContainer, [class*="st-key-row_"] .stElementContainer { position: static; }
.st-key-tile_games a p, .st-key-tile_games a [data-testid="stIconMaterial"] { color: #14211B; }
.st-key-tile_props a p { color: #FFFFFF; }
.st-key-tile_props a [data-testid="stIconMaterial"] { color: var(--yellow); }
[class*="st-key-tile_"] p { margin: 4px 0 0; font-size: 16px; font-weight: 500; }
/* The whole tile or row is the link. */
[class*="st-key-tile_"] a::after, [class*="st-key-row_"] a::after { content: ""; position: absolute; inset: 0; }
.st-key-rows { background: var(--card); border: 1px solid var(--edge); border-radius: 16px; padding: 2px 24px; height: 100%; }
[class*="st-key-row_"] { position: relative; padding: 11px 40px 11px 0; justify-content: center; flex: 1; }
[class*="st-key-row_"] + [class*="st-key-row_"], .st-key-rows > * + * { border-top: 1px solid var(--edge); }
[class*="st-key-row_"] .stPageLink a { position: static; }
[class*="st-key-row_"] a p { font-size: 19px; font-weight: 700; color: var(--ink); }
[class*="st-key-row_"] a [data-testid="stIconMaterial"] { position: absolute; right: 0; top: 50%; transform: translateY(-50%); color: var(--soft); font-size: 28px; }
[class*="st-key-row_"] p { margin: 0; color: var(--soft); font-size: 16px; font-weight: 500; }
.st-key-tested { display: grid; grid-template-columns: 1.3fr 2fr; gap: 24px 60px; margin-top: 20px; }
.st-key-tested h3 { font-size: 44px; line-height: 1; padding: 0 0 10px; }
.st-key-tested p { margin: 0 0 10px; font-weight: 500; }
.st-key-tested .soft { color: var(--soft); }
.st-key-tested .soft a, .st-key-how_link a p { color: var(--ink); font-weight: 700; }
.st-key-how_link a p { text-decoration: underline; text-underline-offset: 4px; }
.numbers { display: grid; grid-template-columns: 1fr 1fr; gap: 24px 40px; }
.big-number strong { font: 800 76px/1 "Barlow Condensed", sans-serif; color: var(--soft); }
.big-number.main strong { color: light-dark(#0E3B2C, #FFD23F); }

@media (max-width: 900px) {
  .st-key-tabs { display: flex; }
  .st-key-top_links { display: none; }
  .st-key-back { display: flex; }
  .stMainBlockContainer { padding-bottom: calc(96px + env(safe-area-inset-bottom)); }
  .st-key-header { padding: 18px var(--side) 22px; }
  .st-key-header .st-key-back { margin-bottom: 14px; }
}
@media (max-width: 380px) { [data-testid="stExpanderDetails"] { padding-left: 4px; padding-right: 4px; } }
@media (max-width: 640px) {
  /* The green stops partway down the next game's card, or fills the header if there is no card. */
  .st-key-hero { --below: 0px; padding: 38px var(--side) 0; background: linear-gradient(#0E3B2C, #0E3B2C) 0 0 / 100% calc(100% - var(--below)) no-repeat; }
  .st-key-hero:has(.next-game) { --below: 110px; }
  .st-key-hero::before { content: ""; position: absolute; inset: 0 0 var(--below); background:
    repeating-linear-gradient(90deg, #7E9A8C 0 3px, transparent 3px 16px) 0 0 / 100% 10px no-repeat,
    repeating-linear-gradient(90deg, transparent 0 61px, #35604D 61px 63px, transparent 63px 78px); }
  .st-key-hero > * { position: relative; }
  .st-key-hero .stHorizontalBlock { gap: 26px; }
  .st-key-hero h1 { font-size: 56px; line-height: .92; max-width: 230px; }
  .st-key-hero .subtitle { font-size: 18px; padding: 12px 0 0; max-width: 250px; }
  .st-key-hero_buttons { display: none; }
  .next-game { padding: 18px 18px 20px; }
  .next-game .winner strong { font-size: 44px; }
  .next-game .winner .chance { font-size: 58px; }
  .st-key-tiles { grid-template-columns: 1fr 1fr; gap: 12px; margin-top: 0; }
  .st-key-tiles > *, .st-key-rows { height: auto; }
  .st-key-tiles > :nth-child(-n+2) { height: 100%; }
  .st-key-tiles > :nth-child(3) { grid-column: 1 / -1; }
  .st-key-tile_games, .st-key-tile_props { padding: 16px; min-height: 140px; }
  [class*="st-key-tile_"] a > span:has([data-testid="stIconMaterial"]) { top: 16px; left: 14px; }
  [class*="st-key-tile_"] a p { font-size: 20px; }
  [class*="st-key-tile_"] a [data-testid="stIconMaterial"] { font-size: 30px; }
  .st-key-rows { padding: 0 16px; }
  .st-key-tested { grid-template-columns: 1fr; margin-top: 8px; }
  .st-key-tested h3 { font-size: 32px; }
  .big-number strong { font-size: 52px; }
  .numbers { gap: 16px; }
}
</style>
"""

# On Streamlit's own hosting, its logo and the owner's picture are fixed in the bottom right corner,
# outside this app. The tabs sit just above them, so neither covers the other.
CLOUD = """
<style>
@media (max-width: 900px) {
  .st-key-tabs { padding-bottom: calc(50px + env(safe-area-inset-bottom)); }
  .stMainBlockContainer { padding-bottom: calc(144px + env(safe-area-inset-bottom)); }
}
</style>
"""
