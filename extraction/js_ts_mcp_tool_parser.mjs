#!/usr/bin/env node
/*
 * JavaScript / TypeScript MCP Tool AST Parser
 *
 * [redacted non-English text]:
 *   [redacted non-English text] MCP Server [redacted non-English text] TypeScript / JavaScript [redacted non-English text]，[redacted non-English text]
 *   TypeScript Compiler API [redacted non-English text] MCP Tool [redacted non-English text] Tool Handler。
 *
 * [redacted non-English text] js_ts_mcp_tool_extractor.py [redacted non-English text]，[redacted non-English text]、
 * [redacted non-English text]、[redacted non-English text]。
 *
 * [redacted non-English text]:
 *   1. [redacted non-English text] Node.js。
 *   2. Node.js [redacted non-English text] typescript [redacted non-English text]。[redacted non-English text]:
 *      - [redacted non-English text]: npm install typescript
 *      - [redacted non-English text]: npm install -g typescript
 *      - [redacted non-English text] TYPESCRIPT_MODULE_PATH [redacted non-English text] typescript [redacted non-English text]
 *
 * [redacted non-English text]:
 *   [redacted non-English text]:
 *     node G:\js_ts_mcp_tool_parser.mjs --check-deps
 *
 *   [redacted non-English text] TS:
 *     node G:\js_ts_mcp_tool_parser.mjs --project-dir G:\servers\demo --language typescript
 *
 *   [redacted non-English text] TS [redacted non-English text] JS:
 *     node G:\js_ts_mcp_tool_parser.mjs --project-dir G:\servers\demo --language both
 *
 * [redacted non-English text]:
 *   --check-deps
 *      [redacted non-English text] typescript Compiler API [redacted non-English text]，[redacted non-English text]。
 *
 *   --project-dir PATH
 *      [redacted non-English text] MCP Server [redacted non-English text]。[redacted non-English text] --check-deps [redacted non-English text]。
 *
 *   --language typescript|javascript|both
 *      [redacted non-English text] TypeScript、JavaScript [redacted non-English text]。[redacted non-English text] both。
 *
 *   --max-file-size-mb N
 *      [redacted non-English text] N MB [redacted non-English text]。[redacted non-English text] 2。
 *
 * [redacted non-English text]:
 *   [redacted non-English text] stdout [redacted non-English text] JSON [redacted non-English text]，[redacted non-English text] tools、stats、failures。
 */

import fs from "fs";
import os from "os";
import path from "path";
import { createRequire } from "module";
import { execFileSync } from "child_process";

const require = createRequire(import.meta.url);

const SKIP_DIRS = new Set([
  ".git",
  ".hg",
  ".svn",
  ".tox",
  ".venv",
  "venv",
  "env",
  "node_modules",
  "__pycache__",
  ".next",
  ".nuxt",
  ".svelte-kit",
  ".turbo",
  ".cache",
  ".parcel-cache",
  "coverage",
  "build",
  "dist",
  "out",
  "target",
  "tmp",
  "temp",
]);

const TS_EXTS = new Set([".ts", ".tsx", ".mts", ".cts"]);
const JS_EXTS = new Set([".js", ".jsx", ".mjs", ".cjs"]);
// AST coverage: direct registerTool identifiers, object definitions, static tool
// arrays/maps, cross-file tool objects, and low-level tools/list dispatch.
const PARSER_BACKEND = "ts_compiler_api_mcp_v2";
const PATTERN_NAMES = [
  "register_tool_inline",
  "register_tool_named_handler",
  "register_tool_identifier",
  "register_tool_wrapper_object",
  "legacy_tool_inline",
  "legacy_tool_named_handler",
  "tool_definition_array",
  "tool_definition_object",
  "tool_definition_object_map",
  "low_level_tools_list_static",
  "low_level_call_dispatch_named",
  "low_level_call_dispatch_inline",
];

function emptyPatternCounts() {
  const counts = {};
  for (const pattern of PATTERN_NAMES) counts[pattern] = 0;
  return counts;
}

function patternCounts(tools) {
  const counts = emptyPatternCounts();
  for (const tool of tools) {
    const pattern = tool.pattern ?? "unknown";
    counts[pattern] = (counts[pattern] ?? 0) + 1;
  }
  return counts;
}

function parseArgs(argv) {
  const args = {
    checkDeps: false,
    help: false,
    projectDir: null,
    language: "both",
    maxFileSizeMb: 2,
  };

  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "-h" || arg === "--help") {
      args.help = true;
    } else if (arg === "--check-deps") {
      args.checkDeps = true;
    } else if (arg === "--project-dir") {
      args.projectDir = argv[++i] ?? null;
    } else if (arg === "--language") {
      args.language = argv[++i] ?? "both";
    } else if (arg === "--max-file-size-mb") {
      args.maxFileSizeMb = Number(argv[++i] ?? "2");
    } else {
      throw new Error(`Unknown argument: ${arg}`);
    }
  }

  if (!["typescript", "javascript", "both"].includes(args.language)) {
    throw new Error("--language must be one of: typescript, javascript, both");
  }
  if (!Number.isFinite(args.maxFileSizeMb) || args.maxFileSizeMb <= 0) {
    throw new Error("--max-file-size-mb must be greater than 0");
  }
  if (!args.help && !args.checkDeps && !args.projectDir) {
    throw new Error("--project-dir is required unless --check-deps is used");
  }

  return args;
}

function helpText() {
  return [
    "JavaScript / TypeScript MCP Tool AST Parser",
    "",
    "[redacted non-English text]:",
    "  node js_ts_mcp_tool_parser.mjs --check-deps",
    "  node js_ts_mcp_tool_parser.mjs --project-dir PATH [--language typescript|javascript|both] [--max-file-size-mb N]",
    "",
    "[redacted non-English text]:",
    "  -h, --help",
    "      [redacted non-English text]。",
    "",
    "  --check-deps",
    "      [redacted non-English text] Node.js [redacted non-English text] TypeScript Compiler API，[redacted non-English text]。",
    "",
    "  --project-dir PATH",
    "      [redacted non-English text] MCP Server [redacted non-English text]。[redacted non-English text] --check-deps [redacted non-English text]。",
    "",
    "  --language typescript|javascript|both",
    "      [redacted non-English text] TypeScript、JavaScript [redacted non-English text]。[redacted non-English text] both。",
    "",
    "  --max-file-size-mb N",
    "      [redacted non-English text] N MB [redacted non-English text] .ts/.tsx/.js/.jsx/.mjs/.cjs [redacted non-English text]。[redacted non-English text] 2。",
    "",
  ].join(os.EOL);
}

function loadTypeScript(args = {}) {
  const attempted = [];
  const packageCandidates = [];

  function addPackageCandidate(candidate) {
    if (candidate && !packageCandidates.includes(candidate)) {
      packageCandidates.push(candidate);
    }
  }

  function addTypeScriptDirCandidate(candidate) {
    if (!candidate) return;
    addPackageCandidate(candidate);
    addPackageCandidate(path.join(candidate, "lib", "typescript.js"));
  }

  function addNodeModulesRoot(root) {
    if (!root) return;
    addTypeScriptDirCandidate(path.join(root, "typescript"));

    let entries = [];
    try {
      entries = fs.readdirSync(root, { withFileTypes: true });
    } catch {
      return;
    }

    for (const entry of entries) {
      if (!entry.isDirectory()) continue;
      const first = path.join(root, entry.name);
      addTypeScriptDirCandidate(path.join(first, "node_modules", "typescript"));

      if (!entry.name.startsWith("@")) continue;
      let scopedEntries = [];
      try {
        scopedEntries = fs.readdirSync(first, { withFileTypes: true });
      } catch {
        continue;
      }
      for (const scopedEntry of scopedEntries) {
        if (!scopedEntry.isDirectory()) continue;
        addTypeScriptDirCandidate(
          path.join(first, scopedEntry.name, "node_modules", "typescript"),
        );
      }
    }
  }

  function isCompilerApi(loaded) {
    return Boolean(
      loaded &&
        typeof loaded.createSourceFile === "function" &&
        loaded.SyntaxKind &&
        loaded.ScriptTarget &&
        loaded.ScriptKind,
    );
  }

  function tryRequire(specifier) {
    try {
      const loaded = require(specifier);
      const moduleValue = loaded.default ?? loaded;
      if (isCompilerApi(moduleValue)) {
        loadedTypeScriptSpecifier = specifier;
        return moduleValue;
      }
      attempted.push(`${specifier}: package loaded but TypeScript Compiler API is unavailable`);
      return null;
    } catch (error) {
      attempted.push(`${specifier}: ${error.message}`);
      return null;
    }
  }

  if (process.env.TYPESCRIPT_MODULE_PATH) {
    const loaded = tryRequire(process.env.TYPESCRIPT_MODULE_PATH);
    if (loaded) return loaded;
  }

  const local = tryRequire("typescript");
  if (local) return local;

  if (args.projectDir) {
    addNodeModulesRoot(path.join(path.resolve(args.projectDir), "node_modules"));
  }
  addNodeModulesRoot(path.join(path.dirname(process.execPath), "node_modules"));
  if (process.env.APPDATA) {
    addNodeModulesRoot(path.join(process.env.APPDATA, "npm", "node_modules"));
  }
  if (process.env.USERPROFILE) {
    addNodeModulesRoot(
      path.join(process.env.USERPROFILE, "AppData", "Roaming", "npm", "node_modules"),
    );
  }
  if (process.env.ProgramFiles) {
    addNodeModulesRoot(path.join(process.env.ProgramFiles, "nodejs", "node_modules"));
  }
  if (process.env["ProgramFiles(x86)"]) {
    addNodeModulesRoot(path.join(process.env["ProgramFiles(x86)"], "nodejs", "node_modules"));
  }

  if (process.env.NODE_PATH) {
    for (const entry of process.env.NODE_PATH.split(path.delimiter)) {
      if (!entry) continue;
      addNodeModulesRoot(entry);
    }
  }

  for (const candidate of packageCandidates) {
    const loaded = tryRequire(candidate);
    if (loaded) return loaded;
  }

  const npmCommands = process.platform === "win32"
    ? ["npm.cmd", "npm.exe", "npm.ps1", "npm"]
    : ["npm"];
  for (const npmCommand of npmCommands) {
    try {
      const npmRoot = execFileSync(npmCommand, ["root", "-g"], {
        encoding: "utf8",
        stdio: ["ignore", "pipe", "ignore"],
        timeout: 5000,
      }).trim();
      if (npmRoot) {
        addNodeModulesRoot(npmRoot);
        const loaded = tryRequire(path.join(npmRoot, "typescript"));
        if (loaded) return loaded;
      }
      break;
    } catch (error) {
      attempted.push(`${npmCommand} root -g: ${error.message}`);
    }
  }

  const message = [
    "Cannot load the 'typescript' package.",
    "Install TypeScript 4.x/5.x with 'npm install typescript' in the project/script directory, or 'npm install -g typescript',",
    "or set TYPESCRIPT_MODULE_PATH to the package directory.",
    "Attempts:",
    ...attempted.map((item) => `  - ${item}`),
  ].join(os.EOL);
  throw new Error(message);
}

let ts = null;
let loadedTypeScriptSpecifier = null;

function pathToText(filePath) {
  return path.resolve(filePath).replaceAll(path.sep, "/");
}

function normalizeRelPath(filePath, rootDir) {
  return path.relative(rootDir, filePath).replaceAll(path.sep, "/");
}

function shouldSkipDir(dirname) {
  return SKIP_DIRS.has(dirname.toLowerCase());
}

function languageForPath(filePath) {
  const basename = path.basename(filePath).toLowerCase();
  const ext = path.extname(filePath).toLowerCase();

  if (basename.endsWith(".d.ts") || basename.endsWith(".d.mts") || basename.endsWith(".d.cts")) {
    return null;
  }
  if (TS_EXTS.has(ext)) return "typescript";
  if (JS_EXTS.has(ext)) return "javascript";
  return null;
}

function languageEnabled(fileLanguage, selectedLanguage) {
  return selectedLanguage === "both" || selectedLanguage === fileLanguage;
}

function scriptKindForPath(filePath) {
  const ext = path.extname(filePath).toLowerCase();
  if (ext === ".tsx") return ts.ScriptKind.TSX;
  if (ext === ".jsx") return ts.ScriptKind.JSX;
  if (JS_EXTS.has(ext)) return ts.ScriptKind.JS;
  return ts.ScriptKind.TS;
}

function discoverFiles(projectDir, selectedLanguage) {
  const files = [];

  function visit(dir) {
    let entries = [];
    try {
      entries = fs.readdirSync(dir, { withFileTypes: true });
    } catch {
      return;
    }

    for (const entry of entries) {
      const fullPath = path.join(dir, entry.name);
      if (entry.isDirectory()) {
        if (!shouldSkipDir(entry.name)) {
          visit(fullPath);
        }
        continue;
      }

      if (!entry.isFile()) continue;
      const fileLanguage = languageForPath(fullPath);
      if (fileLanguage && languageEnabled(fileLanguage, selectedLanguage)) {
        files.push({ filePath: fullPath, language: fileLanguage });
      }
    }
  }

  visit(projectDir);
  files.sort((a, b) => a.filePath.localeCompare(b.filePath));
  return files;
}

function makeEmptyLanguageStats() {
  return {
    parsed_files: 0,
    skipped_large_files: 0,
    parse_failure_count: 0,
  };
}

function makeFailure(serverName, filePath, stage, error, language = null) {
  return {
    server_name: serverName,
    language,
    file_path: filePath,
    stage,
    error_type: error?.name ?? "Error",
    error: String(error?.message ?? error),
  };
}

class ProjectIndex {
  constructor(projectDir) {
    this.projectDir = projectDir;
    this.functionsByName = new Map();
    this.functionsByFileName = new Map();
    this.functionsByQualifiedName = new Map();
    this.functionsByFileQualifiedName = new Map();
    this.stringConstantsByName = new Map();
    this.stringConstantsByFileName = new Map();
    this.objectLiteralsByName = new Map();
    this.objectLiteralsByFileName = new Map();
    this.arrayLiteralsByName = new Map();
    this.arrayLiteralsByFileName = new Map();
    this.importAliasesByFile = new Map();
    this.parsedFiles = [];
  }

  addParsedFile(parsedFile) {
    this.parsedFiles.push(parsedFile);
  }

  addFunction(info) {
    addToMapList(this.functionsByName, info.name, info);
    addToMapList(this.functionsByFileName, `${info.relPath}::${info.name}`, info);

    if (info.qualifiedName) {
      addToMapList(this.functionsByQualifiedName, info.qualifiedName, info);
      addToMapList(
        this.functionsByFileQualifiedName,
        `${info.relPath}::${info.qualifiedName}`,
        info,
      );
    }
  }

  addStringConstant(relPath, name, value) {
    addToMapList(this.stringConstantsByName, name, value);
    this.stringConstantsByFileName.set(`${relPath}::${name}`, value);
  }

  addObjectLiteral(relPath, name, node) {
    addToMapList(this.objectLiteralsByName, name, node);
    this.objectLiteralsByFileName.set(`${relPath}::${name}`, node);
  }

  addArrayLiteral(relPath, name, node) {
    addToMapList(this.arrayLiteralsByName, name, node);
    this.arrayLiteralsByFileName.set(`${relPath}::${name}`, node);
  }

  addImportAlias(relPath, alias, importedName) {
    let aliases = this.importAliasesByFile.get(relPath);
    if (!aliases) {
      aliases = new Map();
      this.importAliasesByFile.set(relPath, aliases);
    }
    aliases.set(alias, importedName);
  }
}

function addToMapList(map, key, value) {
  if (!key) return;
  const existing = map.get(key);
  if (existing) {
    existing.push(value);
  } else {
    map.set(key, [value]);
  }
}

function getOnlyValue(values) {
  if (!values || values.length === 0) return null;
  if (values.length === 1) return values[0];
  return null;
}

function getLocation(sourceFile, node) {
  const start = sourceFile.getLineAndCharacterOfPosition(node.getStart(sourceFile));
  const end = sourceFile.getLineAndCharacterOfPosition(node.getEnd());
  return {
    line: start.line + 1,
    end_line: end.line + 1,
  };
}

function getPropertyNameText(nameNode) {
  if (!nameNode) return null;
  if (ts.isIdentifier(nameNode)) return nameNode.text;
  if (ts.isStringLiteral(nameNode) || ts.isNoSubstitutionTemplateLiteral(nameNode)) {
    return nameNode.text;
  }
  if (ts.isNumericLiteral(nameNode)) return nameNode.text;
  return null;
}

function unwrapExpression(node) {
  let current = node;
  while (
    current &&
    (ts.isParenthesizedExpression(current) ||
      ts.isAsExpression(current) ||
      ts.isTypeAssertionExpression(current) ||
      ts.isNonNullExpression(current) ||
      (ts.isSatisfiesExpression && ts.isSatisfiesExpression(current)))
  ) {
    current = current.expression;
  }
  return current;
}

function isFunctionLikeExpression(node) {
  const unwrapped = unwrapExpression(node);
  return (
    ts.isArrowFunction(unwrapped) ||
    ts.isFunctionExpression(unwrapped) ||
    ts.isFunctionDeclaration(unwrapped)
  );
}

function isAsyncFunctionLike(node) {
  return Boolean(
    node?.modifiers?.some((modifier) => modifier.kind === ts.SyntaxKind.AsyncKeyword),
  );
}

function parameterText(node, sourceFile) {
  return node.parameters.map((parameter) => parameter.getText(sourceFile)).join(", ");
}

function explicitReturnText(node, sourceFile) {
  return node?.type ? node.type.getText(sourceFile) : null;
}

function signatureForFunction(info) {
  const node = info.node;
  const sourceFile = info.sourceFile;
  const asyncPrefix = isAsyncFunctionLike(node) ? "async " : "";
  const params = parameterText(node, sourceFile);
  const returnText = explicitReturnText(node, sourceFile);
  const suffix = returnText ? `: ${returnText}` : "";

  if (ts.isFunctionDeclaration(node)) {
    return `${asyncPrefix}function ${info.name}(${params})${suffix}`;
  }
  if (ts.isFunctionExpression(node)) {
    if (info.declarationKind === "variable") {
      const variableType = info.variableType ? `: ${info.variableType}` : "";
      return `const ${info.name}${variableType} = ${asyncPrefix}function (${params})${suffix}`;
    }
    const namePart = node.name?.text ? ` ${node.name.text}` : "";
    return `${asyncPrefix}function${namePart}(${params})${suffix}`;
  }
  if (ts.isArrowFunction(node)) {
    if (info.declarationKind === "variable") {
      const variableType = info.variableType ? `: ${info.variableType}` : "";
      return `const ${info.name}${variableType} = ${asyncPrefix}(${params})${suffix}`;
    }
    return `${asyncPrefix}(${params})${suffix}`;
  }
  if (ts.isMethodDeclaration(node)) {
    const owner = info.qualifiedName && info.qualifiedName.includes(".")
      ? info.qualifiedName.slice(0, info.qualifiedName.lastIndexOf(".") + 1)
      : "";
    return `${asyncPrefix}${owner}${info.name}(${params})${suffix}`;
  }

  return `${info.name}(...)`;
}

function signatureForInlineFunction(node, sourceFile) {
  const unwrapped = unwrapExpression(node);
  if (!isFunctionLikeExpression(unwrapped)) return null;
  const asyncPrefix = isAsyncFunctionLike(unwrapped) ? "async " : "";
  const params = parameterText(unwrapped, sourceFile);
  const returnText = explicitReturnText(unwrapped, sourceFile);
  const suffix = returnText ? `: ${returnText}` : "";

  if (ts.isFunctionExpression(unwrapped)) {
    return `${asyncPrefix}function (${params})${suffix}`;
  }
  return `${asyncPrefix}(${params})${suffix}`;
}

function collectIndex(index) {
  for (const parsedFile of index.parsedFiles) {
    collectImports(parsedFile, index);
    collectTopLevel(parsedFile.sourceFile, parsedFile, index);
  }
}

function collectImports(parsedFile, index) {
  const sourceFile = parsedFile.sourceFile;
  for (const stmt of sourceFile.statements) {
    if (ts.isImportDeclaration(stmt) && stmt.importClause) {
      const clause = stmt.importClause;
      if (clause.name) {
        index.addImportAlias(parsedFile.relPath, clause.name.text, clause.name.text);
      }
      const namedBindings = clause.namedBindings;
      if (namedBindings && ts.isNamedImports(namedBindings)) {
        for (const element of namedBindings.elements) {
          const alias = element.name.text;
          const importedName = element.propertyName?.text ?? element.name.text;
          index.addImportAlias(parsedFile.relPath, alias, importedName);
        }
      }
    }

    if (ts.isVariableStatement(stmt)) {
      for (const declaration of stmt.declarationList.declarations) {
        if (
          ts.isObjectBindingPattern(declaration.name) &&
          declaration.initializer &&
          isRequireCall(declaration.initializer)
        ) {
          for (const element of declaration.name.elements) {
            if (!ts.isBindingElement(element) || !ts.isIdentifier(element.name)) continue;
            const alias = element.name.text;
            const importedName = element.propertyName && ts.isIdentifier(element.propertyName)
              ? element.propertyName.text
              : alias;
            index.addImportAlias(parsedFile.relPath, alias, importedName);
          }
        }
      }
    }
  }
}

function isRequireCall(node) {
  const unwrapped = unwrapExpression(node);
  return (
    ts.isCallExpression(unwrapped) &&
    ts.isIdentifier(unwrapped.expression) &&
    unwrapped.expression.text === "require"
  );
}

function collectTopLevel(sourceFile, parsedFile, index) {
  function visit(node, scopeParts) {
    if (ts.isFunctionDeclaration(node) && node.name) {
      index.addFunction(makeFunctionInfo(node.name.text, node, parsedFile, scopeParts, "function"));
    }

    if (ts.isVariableDeclaration(node) && ts.isIdentifier(node.name) && node.initializer) {
      const name = node.name.text;
      const initializer = unwrapExpression(node.initializer);

      const value = staticString(initializer, parsedFile, index);
      if (value !== null) {
        index.addStringConstant(parsedFile.relPath, name, value);
      }

      if (ts.isObjectLiteralExpression(initializer)) {
        index.addObjectLiteral(parsedFile.relPath, name, initializer);
        collectObjectLiteralFunctions(name, initializer, parsedFile, index);
      }

      if (ts.isArrayLiteralExpression(initializer)) {
        index.addArrayLiteral(parsedFile.relPath, name, initializer);
      }

      if (ts.isArrowFunction(initializer) || ts.isFunctionExpression(initializer)) {
        index.addFunction(
          makeFunctionInfo(name, initializer, parsedFile, scopeParts, "variable", node.type),
        );
      }
    }

    if (ts.isClassDeclaration(node) && node.name) {
      const classScope = [...scopeParts, node.name.text];
      for (const member of node.members) {
        if (
          ts.isMethodDeclaration(member) &&
          member.name &&
          (ts.isIdentifier(member.name) || ts.isStringLiteral(member.name))
        ) {
          const methodName = getPropertyNameText(member.name);
          if (methodName) {
            index.addFunction(
              makeFunctionInfo(methodName, member, parsedFile, classScope, "method"),
            );
          }
        }
      }
    }

    ts.forEachChild(node, (child) => visit(child, scopeParts));
  }

  visit(sourceFile, []);
}

function collectObjectLiteralFunctions(objectName, objectNode, parsedFile, index) {
  for (const property of objectNode.properties) {
    if (ts.isPropertyAssignment(property)) {
      const key = getPropertyNameText(property.name);
      const initializer = unwrapExpression(property.initializer);
      if (!key) continue;
      if (ts.isArrowFunction(initializer) || ts.isFunctionExpression(initializer)) {
        const info = makeFunctionInfo(key, initializer, parsedFile, [objectName], "object_property");
        index.addFunction(info);
      }
    } else if (ts.isMethodDeclaration(property)) {
      const key = getPropertyNameText(property.name);
      if (!key) continue;
      const info = makeFunctionInfo(key, property, parsedFile, [objectName], "object_method");
      index.addFunction(info);
    }
  }
}

function makeFunctionInfo(name, node, parsedFile, scopeParts, declarationKind, typeNode = null) {
  const location = getLocation(parsedFile.sourceFile, node);
  const qualifiedName = [...scopeParts, name].filter(Boolean).join(".");
  return {
    name,
    qualifiedName,
    node,
    sourceFile: parsedFile.sourceFile,
    relPath: parsedFile.relPath,
    filePath: parsedFile.filePath,
    language: parsedFile.language,
    line: location.line,
    end_line: location.end_line,
    declarationKind,
    variableType: typeNode ? typeNode.getText(parsedFile.sourceFile) : null,
  };
}

function staticString(node, parsedFile, index) {
  const unwrapped = unwrapExpression(node);
  if (!unwrapped) return null;

  if (ts.isStringLiteral(unwrapped) || ts.isNoSubstitutionTemplateLiteral(unwrapped)) {
    return unwrapped.text;
  }

  if (ts.isIdentifier(unwrapped)) {
    const sameFile = index.stringConstantsByFileName.get(`${parsedFile.relPath}::${unwrapped.text}`);
    if (sameFile !== undefined) return sameFile;
    const globalValue = getOnlyValue(index.stringConstantsByName.get(unwrapped.text));
    if (globalValue !== null) return globalValue;
  }

  if (ts.isBinaryExpression(unwrapped) && unwrapped.operatorToken.kind === ts.SyntaxKind.PlusToken) {
    const left = staticString(unwrapped.left, parsedFile, index);
    const right = staticString(unwrapped.right, parsedFile, index);
    if (left !== null && right !== null) return left + right;
  }

  return null;
}

function resolveObjectLiteral(node, parsedFile, index) {
  const unwrapped = unwrapExpression(node);
  if (!unwrapped) return null;
  if (ts.isObjectLiteralExpression(unwrapped)) return unwrapped;
  if (ts.isIdentifier(unwrapped)) {
    const sameFile = index.objectLiteralsByFileName.get(`${parsedFile.relPath}::${unwrapped.text}`);
    if (sameFile) return sameFile;
    return getOnlyValue(index.objectLiteralsByName.get(unwrapped.text));
  }
  return null;
}

function resolveArrayLiteral(node, parsedFile, index) {
  const unwrapped = unwrapExpression(node);
  if (!unwrapped) return null;
  if (ts.isArrayLiteralExpression(unwrapped)) return unwrapped;
  if (ts.isIdentifier(unwrapped)) {
    const sameFile = index.arrayLiteralsByFileName.get(`${parsedFile.relPath}::${unwrapped.text}`);
    if (sameFile) return sameFile;
    return getOnlyValue(index.arrayLiteralsByName.get(unwrapped.text));
  }
  return null;
}

function parsedFileForNode(node, fallbackParsedFile, index) {
  const sourceFile = node?.getSourceFile?.();
  if (!sourceFile) return fallbackParsedFile;
  return (
    index.parsedFiles.find((parsedFile) => parsedFile.sourceFile === sourceFile) ??
    fallbackParsedFile
  );
}

function objectPropertyValue(objectNode, propertyName) {
  if (!objectNode) return null;
  for (const property of objectNode.properties) {
    if (ts.isPropertyAssignment(property)) {
      const key = getPropertyNameText(property.name);
      if (key === propertyName) return property.initializer;
    }
    if (ts.isShorthandPropertyAssignment(property) && property.name.text === propertyName) {
      return property.name;
    }
  }
  return null;
}

function objectPropertyValueAny(objectNode, propertyNames) {
  for (const propertyName of propertyNames) {
    const value = objectPropertyValue(objectNode, propertyName);
    if (value) return value;
  }
  return null;
}

function descriptionFromConfig(node, parsedFile, index) {
  const objectNode = resolveObjectLiteral(node, parsedFile, index);
  if (!objectNode) return null;
  const valueNode = objectPropertyValueAny(objectNode, ["description", "title"]);
  return staticString(valueNode, parsedFileForNode(objectNode, parsedFile, index), index);
}

function propertyAccessName(node) {
  const unwrapped = unwrapExpression(node);
  if (ts.isPropertyAccessExpression(unwrapped)) return unwrapped.name.text;
  return null;
}

function callExpressionName(node) {
  const unwrapped = unwrapExpression(node);
  if (ts.isIdentifier(unwrapped)) return unwrapped.text;
  return propertyAccessName(unwrapped);
}

function isRegisterToolCall(node) {
  return ts.isCallExpression(node) && callExpressionName(node.expression) === "registerTool";
}

function isLegacyToolCall(node) {
  return ts.isCallExpression(node) && callExpressionName(node.expression) === "tool";
}

function isSetRequestHandlerCall(node) {
  return ts.isCallExpression(node) && propertyAccessName(node.expression) === "setRequestHandler";
}

function requestHandlerKind(firstArg, parsedFile, index) {
  const value = staticString(firstArg, parsedFile, index);
  if (value === "tools/call") return "call";
  if (value === "tools/list") return "list";

  const unwrapped = unwrapExpression(firstArg);
  if (ts.isIdentifier(unwrapped)) {
    if (unwrapped.text === "CallToolRequestSchema") return "call";
    if (unwrapped.text === "ListToolsRequestSchema") return "list";
  }
  return null;
}

function resolveHandlerInfo(node, parsedFile, index) {
  const unwrapped = unwrapExpression(node);
  if (!unwrapped) return null;

  if (ts.isIdentifier(unwrapped)) {
    const sameFile = getOnlyValue(index.functionsByFileName.get(`${parsedFile.relPath}::${unwrapped.text}`));
    if (sameFile) return sameFile;

    const aliases = index.importAliasesByFile.get(parsedFile.relPath);
    const importedName = aliases?.get(unwrapped.text);
    if (importedName) {
      const imported = getOnlyValue(index.functionsByName.get(importedName));
      if (imported) return imported;
    }

    return getOnlyValue(index.functionsByName.get(unwrapped.text));
  }

  if (ts.isPropertyAccessExpression(unwrapped)) {
    const fullName = unwrapped.getText(parsedFile.sourceFile);
    const sameFileQualified = getOnlyValue(
      index.functionsByFileQualifiedName.get(`${parsedFile.relPath}::${fullName}`),
    );
    if (sameFileQualified) return sameFileQualified;

    const qualified = getOnlyValue(index.functionsByQualifiedName.get(fullName));
    if (qualified) return qualified;

    const sameFileSimple = getOnlyValue(
      index.functionsByFileName.get(`${parsedFile.relPath}::${unwrapped.name.text}`),
    );
    if (sameFileSimple) return sameFileSimple;
    return getOnlyValue(index.functionsByName.get(unwrapped.name.text));
  }

  if (ts.isCallExpression(unwrapped) && ts.isPropertyAccessExpression(unwrapped.expression)) {
    if (unwrapped.expression.name.text === "bind") {
      return resolveHandlerInfo(unwrapped.expression.expression, parsedFile, index);
    }
  }

  return null;
}

function handlerFromLegacyArgs(args, parsedFile, index) {
  for (let i = args.length - 1; i >= 1; i -= 1) {
    const arg = unwrapExpression(args[i]);
    if (!arg) continue;
    if (isFunctionLikeExpression(arg)) {
      return { node: arg, index: i, kind: "inline" };
    }
    const resolved = resolveHandlerInfo(arg, parsedFile, index);
    if (resolved) {
      return { node: arg, index: i, kind: "named", resolved };
    }
  }
  return null;
}

function descriptionFromLegacyArgs(args, handlerIndex, parsedFile, index) {
  const end = handlerIndex === null ? args.length : handlerIndex;
  for (let i = 1; i < end; i += 1) {
    const value = staticString(args[i], parsedFile, index);
    if (value) return value;
  }
  for (let i = 1; i < end; i += 1) {
    const value = descriptionFromConfig(args[i], parsedFile, index);
    if (value) return value;
  }
  return null;
}

function makeToolRecord({
  serverName,
  language,
  toolName,
  description,
  signature,
  returnText,
  filePath,
  line,
  endLine,
  pattern,
  confidence,
}) {
  return {
    server_name: serverName,
    tool_name: toolName,
    description,
    signature,
    return: returnText,
    language,
    file_path: filePath,
    line,
    end_line: endLine,
    pattern,
    confidence,
  };
}

function recordForInlineHandler(serverName, parsedFile, toolName, description, handlerNode, pattern) {
  const location = getLocation(parsedFile.sourceFile, handlerNode);
  return makeToolRecord({
    serverName,
    language: parsedFile.language,
    toolName,
    description,
    signature: signatureForInlineFunction(handlerNode, parsedFile.sourceFile),
    returnText: explicitReturnText(unwrapExpression(handlerNode), parsedFile.sourceFile),
    filePath: parsedFile.relPath,
    line: location.line,
    endLine: location.end_line,
    pattern,
    confidence: "high",
  });
}

function recordForNamedHandler(serverName, language, toolName, description, handlerInfo, pattern, confidence = "high") {
  return makeToolRecord({
    serverName,
    language,
    toolName,
    description,
    signature: signatureForFunction(handlerInfo),
    returnText: explicitReturnText(handlerInfo.node, handlerInfo.sourceFile),
    filePath: handlerInfo.relPath,
    line: handlerInfo.line,
    endLine: handlerInfo.end_line,
    pattern,
    confidence,
  });
}

function toolDefinitionFromExpression(node, parsedFile, index) {
  const objectNode = resolveObjectLiteral(node, parsedFile, index);
  if (!objectNode) return null;

  const definitionParsedFile = parsedFileForNode(objectNode, parsedFile, index);
  const nameNode = objectPropertyValueAny(objectNode, ["name", "toolName", "tool_name"]);
  const toolName = staticString(nameNode, definitionParsedFile, index);
  if (!toolName) return null;

  const descriptionNode = objectPropertyValueAny(objectNode, [
    "description",
    "title",
    "summary",
  ]);
  const description = staticString(descriptionNode, definitionParsedFile, index);
  const handlerNode = objectPropertyValueAny(objectNode, [
    "handler",
    "callback",
    "cb",
    "execute",
    "run",
    "fn",
  ]);
  const schemaNode = objectPropertyValueAny(objectNode, [
    "inputSchema",
    "input_schema",
    "schema",
  ]);

  if (!description && !handlerNode && !schemaNode) return null;

  return {
    objectNode,
    parsedFile: definitionParsedFile,
    toolName,
    description,
    handlerNode,
  };
}

function recordForToolDefinition(
  serverName,
  fallbackParsedFile,
  definition,
  index,
  pattern = "tool_definition_object",
) {
  const parsedFile = definition.parsedFile ?? fallbackParsedFile;
  const handlerNode = definition.handlerNode ? unwrapExpression(definition.handlerNode) : null;

  if (handlerNode && isFunctionLikeExpression(handlerNode)) {
    return recordForInlineHandler(
      serverName,
      parsedFile,
      definition.toolName,
      definition.description,
      handlerNode,
      pattern,
    );
  }

  const handlerInfo = handlerNode
    ? resolveHandlerInfo(handlerNode, parsedFile, index)
    : null;
  if (handlerInfo) {
    return recordForNamedHandler(
      serverName,
      parsedFile.language,
      definition.toolName,
      definition.description,
      handlerInfo,
      pattern,
      "high",
    );
  }

  const location = getLocation(parsedFile.sourceFile, definition.objectNode);
  return makeToolRecord({
    serverName,
    language: parsedFile.language,
    toolName: definition.toolName,
    description: definition.description,
    signature: null,
    returnText: null,
    filePath: parsedFile.relPath,
    line: location.line,
    endLine: location.end_line,
    pattern,
    confidence: "medium",
  });
}

function shouldInspectToolCollectionName(name) {
  return /tool|definition|catalog|registry/i.test(name ?? "");
}

function extractToolDefinitionArray(
  expression,
  parsedFile,
  serverName,
  index,
  pattern = "tool_definition_array",
) {
  const arrayNode = resolveArrayLiteral(expression, parsedFile, index);
  if (!arrayNode) return [];

  const tools = [];
  for (const element of arrayNode.elements) {
    const definition = toolDefinitionFromExpression(element, parsedFile, index);
    if (definition) {
      tools.push(recordForToolDefinition(serverName, parsedFile, definition, index, pattern));
    }
  }
  return tools;
}

function extractToolDefinitionObjectMap(
  expression,
  parsedFile,
  serverName,
  index,
) {
  const objectNode = resolveObjectLiteral(expression, parsedFile, index);
  if (!objectNode) return [];

  const tools = [];
  for (const property of objectNode.properties) {
    if (!ts.isPropertyAssignment(property)) continue;
    const definition = toolDefinitionFromExpression(property.initializer, parsedFile, index);
    if (definition) {
      tools.push(
        recordForToolDefinition(
          serverName,
          parsedFile,
          definition,
          index,
          "tool_definition_object_map",
        ),
      );
    }
  }
  return tools;
}

function collectListToolDescriptions(parsedFiles, index) {
  const descriptions = new Map();

  for (const parsedFile of parsedFiles) {
    function visit(node) {
      if (isSetRequestHandlerCall(node) && node.arguments.length >= 2) {
        const kind = requestHandlerKind(node.arguments[0], parsedFile, index);
        if (kind === "list") {
          const handler = unwrapExpression(node.arguments[1]);
          const handlerInfo = isFunctionLikeExpression(handler)
            ? { node: handler, sourceFile: parsedFile.sourceFile, relPath: parsedFile.relPath }
            : resolveHandlerInfo(handler, parsedFile, index);
          if (handlerInfo) {
            extractDescriptionsFromListHandler(handlerInfo, parsedFile, index, descriptions);
          }
        }
      }
      ts.forEachChild(node, visit);
    }
    visit(parsedFile.sourceFile);
  }

  return descriptions;
}

function extractDescriptionsFromListHandler(handlerInfo, parsedFile, index, descriptions) {
  const handlerParsedFile = parsedFileForHandler(handlerInfo, parsedFile);
  function visit(node) {
    if (ts.isObjectLiteralExpression(node)) {
      const toolsValue = objectPropertyValue(node, "tools");
      const toolsArray = resolveArrayLiteral(toolsValue, handlerParsedFile, index);
      if (toolsArray) {
        for (const element of toolsArray.elements) {
          const toolObject = resolveObjectLiteral(element, handlerParsedFile, index);
          if (!toolObject) continue;
          const name = staticString(objectPropertyValue(toolObject, "name"), handlerParsedFile, index);
          if (!name) continue;
          const description = staticString(
            objectPropertyValue(toolObject, "description"),
            handlerParsedFile,
            index,
          );
          if (description) descriptions.set(name, description);
        }
      }
    }
    ts.forEachChild(node, visit);
  }
  visit(handlerInfo.node ?? handlerInfo);
}

function parsedFileForHandler(handlerInfo, fallbackParsedFile) {
  if (!handlerInfo?.sourceFile) return fallbackParsedFile;
  return {
    filePath: handlerInfo.filePath ?? fallbackParsedFile.filePath,
    relPath: handlerInfo.relPath ?? fallbackParsedFile.relPath,
    language: handlerInfo.language ?? fallbackParsedFile.language,
    sourceFile: handlerInfo.sourceFile,
  };
}

function extractTools(parsedFile, serverName, index, listDescriptions, failures) {
  const tools = [];

  function visit(node) {
    if (
      ts.isVariableDeclaration(node) &&
      ts.isIdentifier(node.name) &&
      node.initializer &&
      shouldInspectToolCollectionName(node.name.text)
    ) {
      const directDefinition = toolDefinitionFromExpression(
        node.initializer,
        parsedFile,
        index,
      );
      if (directDefinition) {
        tools.push(
          recordForToolDefinition(
            serverName,
            parsedFile,
            directDefinition,
            index,
            "tool_definition_object",
          ),
        );
      }

      tools.push(
        ...extractToolDefinitionArray(
          node.initializer,
          parsedFile,
          serverName,
          index,
          "tool_definition_array",
        ),
      );
      tools.push(
        ...extractToolDefinitionObjectMap(
          node.initializer,
          parsedFile,
          serverName,
          index,
        ),
      );
    }

    if (ts.isObjectLiteralExpression(node)) {
      const toolsValue = objectPropertyValue(node, "tools");
      if (toolsValue) {
        tools.push(
          ...extractToolDefinitionArray(
            toolsValue,
            parsedFile,
            serverName,
            index,
            "low_level_tools_list_static",
          ),
        );
      }
    }

    if (isRegisterToolCall(node)) {
      const objectDefinition = toolDefinitionFromExpression(
        node.arguments[0],
        parsedFile,
        index,
      );
      if (objectDefinition) {
        tools.push(
          recordForToolDefinition(
            serverName,
            parsedFile,
            objectDefinition,
            index,
            "register_tool_wrapper_object",
          ),
        );
      } else {
        const toolName = staticString(node.arguments[0], parsedFile, index);
        if (!toolName) {
          failures.push(makeFailure(serverName, parsedFile.relPath, "dynamic_tool_name", new Error("registerTool tool name is dynamic"), parsedFile.language));
        } else {
          const handler = handlerFromLegacyArgs([...node.arguments], parsedFile, index);
          const description = descriptionFromLegacyArgs(
            [...node.arguments],
            handler?.index ?? null,
            parsedFile,
            index,
          );
          const handlerArg = handler?.node ? unwrapExpression(handler.node) : null;
          const isIdentifierRegistration =
            ts.isIdentifier(unwrapExpression(node.expression));

          if (handler?.kind === "inline" && handlerArg && isFunctionLikeExpression(handlerArg)) {
            tools.push(
              recordForInlineHandler(
                serverName,
                parsedFile,
                toolName,
                description,
                handlerArg,
                isIdentifierRegistration
                  ? "register_tool_identifier"
                  : "register_tool_inline",
              ),
            );
          } else if (handler?.resolved) {
            tools.push(
              recordForNamedHandler(
                serverName,
                parsedFile.language,
                toolName,
                description,
                handler.resolved,
                isIdentifierRegistration
                  ? "register_tool_identifier"
                  : "register_tool_named_handler",
              ),
            );
          } else {
            failures.push(makeFailure(serverName, parsedFile.relPath, "handler_resolution", new Error(`Cannot resolve handler for registerTool(${toolName})`), parsedFile.language));
          }
        }
      }
    } else if (isLegacyToolCall(node)) {
      const toolName = staticString(node.arguments[0], parsedFile, index);
      if (!toolName) {
        failures.push(makeFailure(serverName, parsedFile.relPath, "dynamic_tool_name", new Error("legacy tool name is dynamic"), parsedFile.language));
      } else {
        const handler = handlerFromLegacyArgs([...node.arguments], parsedFile, index);
        const description = descriptionFromLegacyArgs(
          [...node.arguments],
          handler?.index ?? null,
          parsedFile,
          index,
        );

        if (handler?.kind === "inline") {
          tools.push(
            recordForInlineHandler(
              serverName,
              parsedFile,
              toolName,
              description,
              handler.node,
              "legacy_tool_inline",
            ),
          );
        } else if (handler?.resolved) {
          tools.push(
            recordForNamedHandler(
              serverName,
              parsedFile.language,
              toolName,
              description,
              handler.resolved,
              "legacy_tool_named_handler",
            ),
          );
        } else {
          failures.push(makeFailure(serverName, parsedFile.relPath, "handler_resolution", new Error(`Cannot resolve handler for tool(${toolName})`), parsedFile.language));
        }
      }
    } else if (isSetRequestHandlerCall(node) && node.arguments.length >= 2) {
      const kind = requestHandlerKind(node.arguments[0], parsedFile, index);
      if (kind === "call") {
        const handlerArg = unwrapExpression(node.arguments[1]);
        const handlerInfo = isFunctionLikeExpression(handlerArg)
          ? makeInlineDispatchHandlerInfo(handlerArg, parsedFile)
          : resolveHandlerInfo(handlerArg, parsedFile, index);
        if (handlerInfo) {
          tools.push(
            ...extractDispatchTools(
              handlerInfo,
              parsedFile,
              serverName,
              index,
              listDescriptions,
            ),
          );
        }
      }
    }

    ts.forEachChild(node, visit);
  }

  visit(parsedFile.sourceFile);
  return tools;
}

function makeInlineDispatchHandlerInfo(node, parsedFile) {
  const location = getLocation(parsedFile.sourceFile, node);
  return {
    name: "<tools_call_handler>",
    qualifiedName: "<tools_call_handler>",
    node,
    sourceFile: parsedFile.sourceFile,
    relPath: parsedFile.relPath,
    filePath: parsedFile.filePath,
    language: parsedFile.language,
    line: location.line,
    end_line: location.end_line,
    declarationKind: "inline_dispatch_handler",
    variableType: null,
  };
}

function expressionEndsWithName(node) {
  const unwrapped = unwrapExpression(node);
  if (ts.isIdentifier(unwrapped)) {
    return unwrapped.text === "name";
  }
  if (ts.isPropertyAccessExpression(unwrapped)) {
    if (unwrapped.name.text === "name") return true;
    return expressionEndsWithName(unwrapped.expression);
  }
  if (ts.isElementAccessExpression(unwrapped)) {
    const argument = unwrapExpression(unwrapped.argumentExpression);
    return Boolean(
      argument &&
        ((ts.isStringLiteral(argument) && argument.text === "name") ||
          (ts.isNoSubstitutionTemplateLiteral(argument) && argument.text === "name")),
    );
  }
  return false;
}

function extractDispatchTools(handlerInfo, parsedFile, serverName, index, listDescriptions) {
  const tools = [];
  const handlerParsedFile = parsedFileForHandler(handlerInfo, parsedFile);

  function visit(node) {
    if (ts.isSwitchStatement(node) && expressionEndsWithName(node.expression)) {
      for (const clause of node.caseBlock.clauses) {
        if (!ts.isCaseClause(clause)) continue;
        const toolName = staticString(clause.expression, handlerParsedFile, index);
        if (!toolName) continue;
        tools.push(
          dispatchRecordForStatements(
            clause.statements,
            toolName,
            listDescriptions.get(toolName) ?? null,
            handlerInfo,
            handlerParsedFile,
            serverName,
            index,
          ),
        );
      }
    }

    if (ts.isIfStatement(node)) {
      const toolName = toolNameFromIfCondition(node.expression, handlerParsedFile, index);
      if (toolName) {
        const statements = statementList(node.thenStatement);
        tools.push(
          dispatchRecordForStatements(
            statements,
            toolName,
            listDescriptions.get(toolName) ?? null,
            handlerInfo,
            handlerParsedFile,
            serverName,
            index,
          ),
        );
      }
    }

    ts.forEachChild(node, visit);
  }

  visit(handlerInfo.node);
  return tools.filter(Boolean);
}

function statementList(statement) {
  if (!statement) return [];
  if (ts.isBlock(statement)) return [...statement.statements];
  return [statement];
}

function toolNameFromIfCondition(condition, parsedFile, index) {
  const unwrapped = unwrapExpression(condition);
  if (!ts.isBinaryExpression(unwrapped)) return null;
  const allowedOperators = new Set([
    ts.SyntaxKind.EqualsEqualsEqualsToken,
    ts.SyntaxKind.EqualsEqualsToken,
  ]);
  if (!allowedOperators.has(unwrapped.operatorToken.kind)) return null;

  const leftName = expressionEndsWithName(unwrapped.left);
  const rightName = expressionEndsWithName(unwrapped.right);
  if (leftName) return staticString(unwrapped.right, parsedFile, index);
  if (rightName) return staticString(unwrapped.left, parsedFile, index);
  return null;
}

function dispatchRecordForStatements(
  statements,
  toolName,
  description,
  handlerInfo,
  parsedFile,
  serverName,
  index,
) {
  const call = findLikelyEntryCall(statements);
  if (call) {
    const handler = resolveHandlerInfo(call.expression, parsedFile, index);
    if (handler) {
      return recordForNamedHandler(
        serverName,
        parsedFile.language,
        toolName,
        description,
        handler,
        "low_level_call_dispatch_named",
        "medium",
      );
    }
  }

  const firstStatement = statements[0] ?? handlerInfo.node;
  const location = getLocation(parsedFile.sourceFile, firstStatement);
  const asyncPrefix = isAsyncFunctionLike(handlerInfo.node) ? "async " : "";
  const params = parameterText(handlerInfo.node, handlerInfo.sourceFile);
  return makeToolRecord({
    serverName,
    language: parsedFile.language,
    toolName,
    description,
    signature: `${asyncPrefix}(${params}) => inline_dispatch_branch("${toolName}")`,
    returnText: null,
    filePath: parsedFile.relPath,
    line: location.line,
    endLine: location.end_line,
    pattern: "low_level_call_dispatch_inline",
    confidence: "low",
  });
}

function findLikelyEntryCall(statements) {
  for (const statement of statements) {
    const found = findLikelyEntryCallInNode(statement);
    if (found) return found;
  }
  return null;
}

function findLikelyEntryCallInNode(node) {
  if (ts.isReturnStatement(node) && node.expression) {
    return unwrapCallExpression(node.expression);
  }

  if (ts.isExpressionStatement(node)) {
    return unwrapCallExpression(node.expression);
  }

  if (ts.isVariableStatement(node)) {
    for (const declaration of node.declarationList.declarations) {
      if (!declaration.initializer) continue;
      const call = unwrapCallExpression(declaration.initializer);
      if (call) return call;
    }
    return null;
  }
  if (ts.isThrowStatement(node)) return null;

  let result = null;
  ts.forEachChild(node, (child) => {
    if (!result) result = findLikelyEntryCallInNode(child);
  });
  return result;
}

function unwrapCallExpression(node) {
  const unwrapped = unwrapExpression(node);
  if (!unwrapped) return null;
  if (ts.isCallExpression(unwrapped)) return unwrapped;
  if (ts.isAwaitExpression(unwrapped)) return unwrapCallExpression(unwrapped.expression);
  if (ts.isParenthesizedExpression(unwrapped)) return unwrapCallExpression(unwrapped.expression);
  return null;
}

function deduplicate(tools) {
  const confidenceRank = {
    low: 0,
    medium: 1,
    high: 2,
  };

  function quality(tool) {
    return (
      (tool.description ? 8 : 0) +
      (tool.signature ? 4 : 0) +
      (tool.return ? 2 : 0) +
      (confidenceRank[tool.confidence] ?? 0)
    );
  }

  const byKey = new Map();
  for (const tool of tools) {
    const key = `${tool.language}::${String(tool.tool_name ?? "").trim().toLowerCase()}`;
    const existing = byKey.get(key);
    if (!existing || quality(tool) > quality(existing)) {
      byKey.set(key, tool);
    }
  }
  return [...byKey.values()];
}

function runProject(args) {
  const projectDir = path.resolve(args.projectDir);
  const serverName = path.basename(projectDir);
  const maxFileBytes = Math.floor(args.maxFileSizeMb * 1024 * 1024);
  const index = new ProjectIndex(projectDir);
  const failures = [];
  const stats = {
    typescript: makeEmptyLanguageStats(),
    javascript: makeEmptyLanguageStats(),
  };
  const tools = {
    typescript: [],
    javascript: [],
  };

  const files = discoverFiles(projectDir, args.language);
  for (const item of files) {
    const relPath = normalizeRelPath(item.filePath, projectDir);
    let fileSize = 0;
    try {
      fileSize = fs.statSync(item.filePath).size;
    } catch (error) {
      failures.push(makeFailure(serverName, relPath, "stat", error, item.language));
      continue;
    }

    if (fileSize > maxFileBytes) {
      stats[item.language].skipped_large_files += 1;
      continue;
    }

    let source = "";
    try {
      source = fs.readFileSync(item.filePath, "utf8");
    } catch (error) {
      failures.push(makeFailure(serverName, relPath, "read", error, item.language));
      continue;
    }

    try {
      const sourceFile = ts.createSourceFile(
        item.filePath,
        source,
        ts.ScriptTarget.Latest,
        true,
        scriptKindForPath(item.filePath),
      );
      const parsedFile = {
        filePath: item.filePath,
        relPath,
        language: item.language,
        sourceFile,
      };
      index.addParsedFile(parsedFile);
      stats[item.language].parsed_files += 1;
    } catch (error) {
      stats[item.language].parse_failure_count += 1;
      failures.push(makeFailure(serverName, relPath, "parse", error, item.language));
    }
  }

  collectIndex(index);
  const listDescriptions = collectListToolDescriptions(index.parsedFiles, index);

  for (const parsedFile of index.parsedFiles) {
    const fileTools = extractTools(parsedFile, serverName, index, listDescriptions, failures);
    tools[parsedFile.language].push(...fileTools);
  }

  const rawToolCounts = {
    typescript: tools.typescript.length,
    javascript: tools.javascript.length,
  };
  const rawPatternCounts = {
    typescript: patternCounts(tools.typescript),
    javascript: patternCounts(tools.javascript),
  };

  tools.typescript = deduplicate(tools.typescript);
  tools.javascript = deduplicate(tools.javascript);

  return {
    schema_version: 2,
    parser_backend: PARSER_BACKEND,
    server_name: serverName,
    project_path: pathToText(projectDir),
    language: args.language,
    tools,
    raw_tool_counts: rawToolCounts,
    pattern_counts_raw: rawPatternCounts,
    stats,
    failures,
    pattern_names: PATTERN_NAMES,
  };
}

function main() {
  try {
    const args = parseArgs(process.argv.slice(2));
    if (args.help) {
      process.stdout.write(helpText());
      return 0;
    }

    ts = loadTypeScript(args);

    if (args.checkDeps) {
      process.stdout.write(
        JSON.stringify({
          ok: true,
          typescript_version: ts.version,
          typescript_module_path: loadedTypeScriptSpecifier,
          parser_backend: PARSER_BACKEND,
        }) + "\n",
      );
      return 0;
    }

    const result = runProject(args);
    process.stdout.write(JSON.stringify(result) + "\n");
    return 0;
  } catch (error) {
    process.stderr.write(String(error?.stack ?? error?.message ?? error) + os.EOL);
    return 1;
  }
}

process.exitCode = main();
