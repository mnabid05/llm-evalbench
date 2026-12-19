"use strict";
const tools = document.querySelector(".tools");
const [search, outcome, tag] = tools.querySelectorAll("input,select");
const cases = [...document.querySelectorAll(".case")];
const expand = document.querySelector("#expand");
const visible = () => cases.filter(item => !item.hidden);

function updateExpand() {
  const rows = visible();
  expand.disabled = !rows.length;
  expand.textContent = rows.length && rows.every(item => item.open) ? "Collapse all" : "Expand all";
}

function update() {
  const term = search.value.trim().toLowerCase();
  for (const item of cases) {
    const data = item.dataset;
    item.hidden = !data.id.toLowerCase().includes(term)
      || (outcome.value !== "" && !data.flags.split(" ").includes(outcome.value))
      || (tag.value !== "" && !data.tags.split(" ").includes(tag.value));
  }
  const count = visible().length;
  document.querySelector("output").textContent = count + " of " + cases.length + " cases";
  document.querySelector("#empty").hidden = count !== 0;
  updateExpand();
}

tools.addEventListener("input", update);
tools.addEventListener("change", update);
document.querySelector("#reset").addEventListener("click", () => {
  search.value = outcome.value = tag.value = "";
  update();
  search.focus();
});
expand.addEventListener("click", () => {
  const rows = visible();
  const open = !rows.every(item => item.open);
  for (const item of rows) item.open = open;
  updateExpand();
});
for (const item of cases) item.addEventListener("toggle", updateExpand);
tools.hidden = false;
update();
