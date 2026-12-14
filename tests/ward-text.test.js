const assert = require("node:assert/strict");
const test = require("node:test");
const {caption, verdicts} = require("../ui/ward-text.js");

test("navigation, privacy decisions and every status have both languages", () => {
  for (const key of ["overview","inspect","setup","fleet","cancel","liveCheck","askLive","checkingFiles","changedFiles","lowMotion"]) {
    const pair = ["zh","en"].map(lang=>caption(lang,key));
    assert.ok(pair.every(text=>text && text!==key), key);
    assert.notEqual(pair[0],pair[1]);
  }
  for(const row of Object.values(verdicts)){
    assert.equal(row.length,5);
    assert.ok(row.slice(0,4).every(s=>typeof s==="string" && s.length>1));
    assert.notEqual(row[0],row[2]);
  }
});
