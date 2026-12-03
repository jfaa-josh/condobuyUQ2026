// Values the PAGE rejects before the server sees them (blank, out of range, a name with spaces ...). Such a value is
// NOT stored in the inputs, so what's on screen differs from what a save or a run would use: the input is marked
// (aria-invalid) until it's fixed, and pages/check.js counts every marked input and blocks Save and Run meanwhile.
// An editor's `err` box shows the messages of every input reporting to it, or else a passing note.

import { invalidChanged } from "./state.js";

function paint(err) {
  const live = [...(err._inputs || [])].filter((i) => i.isConnected && i._rejected);
  err.textContent = [...new Set(live.map((i) => i._rejected))].join(" · ") || err._note || "";
}

// The shown value is not usable: mark the input and say why.
export function reject(input, err, message) {
  input._rejected = message;
  input.setAttribute("aria-invalid", "true");
  (err._inputs || (err._inputs = new Set())).add(input);
  paint(err);
  invalidChanged();
}

// The shown value is fine (the caller stores it).
export function accept(input, err) {
  const was = input._rejected;
  input._rejected = null; err._note = "";
  input.removeAttribute("aria-invalid");
  paint(err);
  if (was) invalidChanged();
}

// A passing note: the action was refused and nothing changed ("keep at least one plan").
export function note(err, message) { err._note = message; paint(err); }

// Every rejected input now on the input pages. Redrawn rows drop out by themselves.
export function rejectedInputs() {
  document.querySelectorAll(".deck-section .f-err").forEach((e) => { if (e._inputs) paint(e); });
  return [...document.querySelectorAll('.deck-section [aria-invalid="true"]')];
}
