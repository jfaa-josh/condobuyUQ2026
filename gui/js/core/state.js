// The inputs being edited: ONE object in the session format (sessions.py: the deck shape with its
// {kind, value} wrappers dropped; a sweep is a plain list). Editors mutate it in place and then call changed(); opening a
// session swaps its contents (replaceDeck) and the input pages are rebuilt (pages/inputs.js).


export const deck = {};

export const get = (path) => path.split(".").reduce((o, k) => o[k], deck);
export const set = (path, v) => { const ks = path.split("."); const last = ks.pop(); ks.reduce((o, k) => o[k], deck)[last] = v; };

export function replaceDeck(inputs) {
  Object.keys(deck).forEach((k) => delete deck[k]);
  Object.assign(deck, JSON.parse(JSON.stringify(inputs)));
}

// What an edit triggers (app.js sets it to pages/inputs.js's refresh: repaint previews, flag unsaved, re-check).
export let onChanged = null;
export function setChangeHandler(fn) { onChanged = fn; }
export function changed() { if (onChanged) onChanged(); }

// What a value the page rejects, or its fix, triggers (core/invalid.js; app.js sets it to pages/check.js's handler).
export let onInvalid = null;
export function setInvalidHandler(fn) { onInvalid = fn; }
export function invalidChanged() { if (onInvalid) onInvalid(); }
