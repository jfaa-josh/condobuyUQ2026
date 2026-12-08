// The name on screen, in ONE place (the Python package keeps its own name, condobuyuq2026). The subtitle under it
// follows the comparison picked under What to compare (scenario.comparison).

export const APP_NAME = "Upshot";

// scenario.comparison -> {short: under the app name, question: the Start page's title, other: the other side in words}.
export const COMPARISONS = {
  rent_and_invest: { label: "Renting and investing", short: "Buy, or rent and invest?", other: "renting and investing",
    question: "Should you buy the property, or rent and invest?",
    text: "You rent a place to live and invest the cash you'd have put into the property." },
  invest_only: { label: "Investing only", short: "Buy, or just invest?", other: "investing the cash",
    question: "Should you buy the property, or just invest the cash?",
    text: "You invest the cash you'd have put into the property. Nothing else changes: no rent, no other lodging." },
  another_property: { label: "Another property", short: "", other: "", question: "", text: "Compare two properties. Coming later.", planned: true }
};
export const comparisonOf = (deck) => COMPARISONS[(deck.scenario || {}).comparison] || COMPARISONS.rent_and_invest;

// The app bar's name and subtitle, the tab title and the Start page's question, for the open inputs' comparison.
export function paintBrand(deck) {
  const c = comparisonOf(deck), name = document.querySelector(".brand .brand-name"), sub = document.querySelector(".brand b");
  if (name) name.textContent = APP_NAME;
  if (sub) sub.textContent = c.short;
  document.title = APP_NAME + " · " + c.short;
  const start = document.getElementById("t-start");
  if (start && c.question) start.textContent = c.question;
}
