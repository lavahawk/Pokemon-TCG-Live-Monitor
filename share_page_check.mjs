// Runs the share page's decoder (docs/d/index.html) on cases from test_deck_share.py; must match deck_share.py.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
const root = fileURLToPath(new URL("./", import.meta.url));
const html = readFileSync(root + "docs/d/index.html", "utf8");
const script = html.split("<script>")[1].split("</script>")[0].split("(async () => {")[0];
const mod = new Function("atob", "TextDecoder", "DecompressionStream", "Blob", "Response",
  script + "; return { decode, exportText, stacked, printGroups };")(atob, TextDecoder, DecompressionStream, Blob, Response);
const table = readFileSync(root + "docs/d/cards_v1.txt", "utf8").split(/\r?\n/).filter(l => l.trim() && !l.startsWith("#"));
const cases = JSON.parse(readFileSync(process.argv[2], "utf8"));
let bad = 0;
for (const c of cases) {
  const text = mod.exportText(await mod.decode(c.token, table));
  if (text !== c.text) { bad++; console.log("MISMATCH", c.token.slice(0, 20)); console.log(text); console.log(c.text); }
}
for (const junk of ["zzz", "a!!!!", "aAAAA", "b" + "A".repeat(40)]) {
  try { await mod.decode(junk, table); console.log("ACCEPTED", junk); bad++; } catch { /* expected */ }
}
// Stacking prints on the page (what's shown; the copied list keeps them all).
{
  const shown = mod.printGroups(["# test", "TWM 128|PRE 71|ASC 247", "MEG 131|SVI 196", "MEG 114|LOR-TG 24"].join(String.fromCharCode(10)));
  const card = (qty, name, set, number) => ({ qty, name, set, number });
  const [pk, tr, en] = mod.stacked([
    [card(3, "Dreepy", "ASC", "247"), card(1, "Dreepy", "PRE", "71"), card(3, "Gastly", "POR", "48"),
     card(1, "Gastly", "POR", "48"), card(1, "Gastly", "XXX", "9")],
    [card(2, "Ultra Ball", "SVI", "196"), card(2, "Ultra Ball", "MEG", "131"), card(2, "Boss's Orders", "LOR-TG", "24"),
     card(2, "Pyroduct", "DLR", "94"), card(2, "Pyroduct", "DLR", "95")],
    [card(4, "Basic {R} Energy", "MEE", "2"), card(2, "Basic {R} Energy", "SVE", "2")],
  ], shown);
  const got = [pk, tr, en].map(s => s.map(c => `${c.qty} ${c.set} ${c.number}`).join(", "));
  const want = ["4 TWM 128, 4 POR 48, 1 XXX 9", "4 MEG 131, 2 MEG 114, 4 DLR 94", "6 MEE 2"];
  got.forEach((g, i) => { if (g !== want[i]) { bad++; console.log("STACK", i, g, "!=", want[i]); } });
}
console.log(bad ? `${bad} failures` : `all ${cases.length} cases match`);
process.exit(bad ? 1 : 0);
