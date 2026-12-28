#!/usr/bin/env node
const { spawnSync } = require("child_process");
const fs = require("fs");
const path = require("path");

const [command, ...options] = process.argv.slice(2);

if (command !== "init" && command !== "app") {
  console.log("Usage:");
  console.log("  npx pandexai app     opens PandexAI in the browser, for the files in this folder");
  console.log("  npx pandexai init    adds the /pandex commands for Claude Code and similar tools");
  process.exit(1);
}

const cwd = process.cwd();
const isWindows = process.platform === "win32";
const packageRoot = path.join(__dirname, "..");
const pandexDir = path.join(cwd, ".pandex");
const venvDir = path.join(pandexDir, "venv");
const venvPython = isWindows ? path.join(venvDir, "Scripts", "python.exe") : path.join(venvDir, "bin", "python");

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

// Python with pandas in a folder of its own, so nothing else on the computer changes.
function createEnvironment() {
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

  console.log("Installing pandas into the virtual environment...");
  const installResult = spawnSync(venvPython, ["-m", "pip", "install", "--quiet", "--disable-pip-version-check", "pandas", "openpyxl"], { stdio: "inherit" });
  if (installResult.status !== 0) {
    console.error("ERROR: Failed to install pandas.");
    process.exit(1);
  }
}

if (command === "app") {
  openApp();
  process.exit(0);
}

console.log("Setting up PandexAI...");
createEnvironment();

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
console.log("  /pandex calculate <file>         one exact number, or a ranking");
console.log("  /pandex validate <file>          check it against your rules");
console.log("  /pandex compare <old> <new>      see what changed");
console.log("  /pandex anomalies <file> ...     find what doesn't fit");
console.log("  /pandex dashboard <file>         an interactive dashboard to click through and edit");
console.log("");
console.log("Without an AI CLI: npx pandexai app opens everything in the browser, with buttons.");

// The app for this folder. Its program goes into .pandex, so that the folder holds nothing but
// the person's files and one file to start it with a double-click.
function openApp() {
  const ready = fs.existsSync(venvPython) && spawnSync(venvPython, ["-c", "import pandas, openpyxl"]).status === 0;
  if (!ready) {
    console.log("Setting up PandexAI. This takes a minute or two, only the first time...");
    createEnvironment();
  }
  const program = path.join(pandexDir, "program");
  fs.rmSync(program, { recursive: true, force: true });
  fs.cpSync(path.join(packageRoot, "scripts"), path.join(program, "scripts"), { recursive: true, filter: file => !file.includes("__pycache__") });
  fs.writeFileSync(path.join(program, "scripts", "version.txt"), require(path.join(packageRoot, "package.json")).version);
  const starter = writeStarter();
  if (isWindows) spawnSync("attrib", ["+h", pandexDir]);

  const result = spawnSync(venvPython, ["-X", "utf8", path.join(program, "scripts", "app.py"), cwd, ...options], { encoding: "utf8" });
  let report = {};
  try {
    report = JSON.parse(result.stdout);
  } catch {
    report = { error: result.stderr || "The app didn't start." };
  }
  if (report.error) {
    console.error(`ERROR: ${report.error}`);
    process.exit(1);
  }
  if (options.includes("--stop")) {
    console.log(report.closed ? "PandexAI is closed." : "PandexAI wasn't open in this folder.");
    return;
  }
  const shown = options.includes("--no-browser") ? "PandexAI is running. Open this address:" : "PandexAI is open in your browser. If you don't see it, open this address:";
  console.log(report.already_open ? "PandexAI was already open. Here it is again:" : shown);
  console.log(`  ${report.address}`);
  console.log(`Next time, double-click "${starter}" in this folder.`);
}

function writeStarter() {
  const name = isWindows ? "Start PandexAI.cmd" : process.platform === "darwin" ? "Start PandexAI.command" : "Start PandexAI.sh";
  const lines = isWindows ? [
    "@echo off",
    'rem Opens PandexAI for this folder. Made by "npx pandexai app".',
    'cd /d "%~dp0"',
    'if not exist ".pandex\\venv\\Scripts\\pythonw.exe" goto missing',
    'start "" ".pandex\\venv\\Scripts\\pythonw.exe" -X utf8 ".pandex\\program\\scripts\\app.py"',
    "exit /b 0",
    ":missing",
    "echo PandexAI isn't set up in this folder. Open a terminal here and type: npx pandexai app",
    "pause",
  ] : [
    "#!/bin/sh",
    '# Opens PandexAI for this folder. Made by "npx pandexai app".',
    'cd "$(dirname "$0")" || exit 1',
    "exec .pandex/venv/bin/python -X utf8 .pandex/program/scripts/app.py",
  ];
  fs.writeFileSync(path.join(cwd, name), lines.join(isWindows ? "\r\n" : "\n") + (isWindows ? "\r\n" : "\n"), { mode: 0o755 });
  return name;
}
