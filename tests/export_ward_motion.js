// Optional artist handoff. Serialize exactly the motion3 tracks the offline UI samples.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const {clips} = require("../ui/ward-clips.js");

const output = process.argv[2];
if (!output || process.argv.length!==3) throw Error("Usage: node tests/export_ward_motion.js NEW_DIRECTORY");
fs.mkdirSync(output);
for (const [name,clip] of Object.entries(clips)) {
  const file=path.join(output,name+".motion3.json");
  fs.writeFileSync(file, JSON.stringify(clip,null,2)+"\n", {flag:"wx"});
  console.log(name, clip.Meta.Duration+"s", clip.Meta.CurveCount+" tracks");
}
