#!/usr/bin/env node
const { spawnSync } = require("child_process");
const fs = require("fs");
const path = require("path");

const args = process.argv.slice(2);
const command = args[0];

if (command !== "init") {
  console.log("Usage: npx pandexai init");
  process.exit(1);
}

const cwd = process.cwd();
const isWindows = process.platform === "win32";
const pandexDir = path.join(cwd, ".pandex");
const venvDir = path.join(pandexDir, "venv");

function findPython() {
  const candidates = [["python3"], ["python"]];
  if (isWindows) candidates.push(["py", "-3"]);
  let tooOld = null;
  for (const [name, ...prefix] of candidates) {
    const script = "import sys; print('%d.%d' % sys.version_info[:2])";
    const result = spawnSync(name, [...prefix, "-c", script], { encoding: "utf8" });
    if (result.status !== 0) continue;
    const version = result.stdout.trim();
    const [major, minor] = version.split(".").map(Number);
    if (major === 3 && minor >= 10) return { name, prefix, version };
    tooOld = version;
  }
  return { tooOld };
}

console.log("Setting up PandexAI...");

const python = findPython();
if (!python.name) {
  if (python.tooOld) {
    console.error(`ERROR: Found Python ${python.tooOld}, but PandexAI needs Python 3.10 or newer.`);
  } else {
    console.error("ERROR: No Python installation found on your PATH.");
    console.error("PandexAI needs Python 3.10 or newer to run its data scripts.");
  }
  console.error("Install Python from https://python.org and try again.");
  process.exit(1);
}
console.log(`Found Python ${python.version}: ${[python.name, ...python.prefix].join(" ")}`);

if (!fs.existsSync(venvDir)) {
  console.log("Creating virtual environment at .pandex/venv ...");
  const venvResult = spawnSync(python.name, [...python.prefix, "-m", "venv", venvDir], { stdio: "inherit" });
  if (venvResult.status !== 0) {
    console.error("ERROR: Failed to create virtual environment.");
    process.exit(1);
  }
} else {
  console.log(".pandex/venv already exists, skipping creation.");
}
fs.writeFileSync(path.join(pandexDir, ".gitignore"), "*\n");

const venvPython = isWindows
  ? path.join(venvDir, "Scripts", "python.exe")
  : path.join(venvDir, "bin", "python");

console.log("Installing pandas into the virtual environment...");
const installResult = spawnSync(venvPython, ["-m", "pip", "install", "--quiet", "pandas", "openpyxl"], { stdio: "inherit" });
if (installResult.status !== 0) {
  console.error("ERROR: Failed to install pandas.");
  process.exit(1);
}

const packageRoot = path.join(__dirname, "..");
const filesToCopy = ["SKILL.md", "commands", "scripts", ".claude"];
const backupDir = path.join(pandexDir, "backup", new Date().toISOString().replace(/[:.]/g, "-"));
let replaced = 0;

// The project may already have its own scripts/clean.py or SKILL.md, so nothing
// different is overwritten without keeping a copy.
function backUpIfDifferent(src, dest) {
  if (!fs.existsSync(dest) || fs.readFileSync(dest).equals(fs.readFileSync(src))) return;
  const backup = path.join(backupDir, path.relative(cwd, dest));
  fs.mkdirSync(path.dirname(backup), { recursive: true });
  fs.copyFileSync(dest, backup);
  replaced += 1;
}

function copyRecursive(src, dest) {
  const stat = fs.statSync(src);
  if (stat.isDirectory()) {
    if (!fs.existsSync(dest)) fs.mkdirSync(dest, { recursive: true });
    for (const entry of fs.readdirSync(src)) {
      copyRecursive(path.join(src, entry), path.join(dest, entry));
    }
  } else {
    backUpIfDifferent(src, dest);
    fs.copyFileSync(src, dest);
  }
}

console.log("Copying PandexAI files into your project...");
for (const item of filesToCopy) {
  const src = path.join(packageRoot, item);
  const dest = path.join(cwd, item);
  if (src !== dest && fs.existsSync(src)) {
    copyRecursive(src, dest);
  }
}
if (replaced > 0) {
  console.log(`Replaced ${replaced} existing file(s). The previous versions are in ${path.relative(cwd, backupDir)}`);
}

console.log("");
console.log("PandexAI is ready. Inside your AI CLI, try:");
console.log("  /pandex clean <file>             fix duplicates, blanks and formatting");
console.log("  /pandex gather <file> <file>     combine files into one");
console.log("  /pandex analyze <file>           trends, correlations, comparisons");
console.log("  /pandex validate <file>          check it against your rules");
console.log("  /pandex compare <old> <new>      see what changed");
console.log("  /pandex anomalies <file> ...     find what doesn't fit");
console.log("  /pandex dashboard <file>         an interactive dashboard to click through and edit");
