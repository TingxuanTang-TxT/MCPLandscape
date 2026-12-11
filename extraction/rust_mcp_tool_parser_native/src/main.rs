//! Native Rust AST parser for extracting MCP tools.
//!
//! The parser intentionally analyzes source code only. It never builds or
//! executes the scanned MCP Server projects.

use quote::ToTokens;
use serde_json::{json, Map, Value};
use std::collections::HashMap;
use std::env;
use std::fs;
use std::path::{Path, PathBuf};
use syn::parse::Parser;
use syn::punctuated::Punctuated;
use syn::spanned::Spanned;
use syn::visit::{self, Visit};
use syn::{
    Attribute, Block, Expr, ExprCall, ExprMacro, ExprMethodCall, ExprStruct, ImplItemFn, ItemConst,
    ItemFn, ItemImpl, Lit, LitStr, Member, Meta, PathArguments, ReturnType, Token,
};
use walkdir::WalkDir;

const LANGUAGE: &str = "rust";
const PARSER_BACKEND: &str = "syn_native";
const PATTERN_NAMES: &[&str] = &[
    "rust_tool_attribute",
    "rust_tool_attribute_doc",
    "rust_rmcp_tool_router",
    "rust_rmcp_tool_handler",
    "rust_tool_trait_impl",
    "rust_tool_definition_struct",
    "rust_server_handler_list_tools",
    "rust_tool_constructor_call",
    "rust_tool_registry_registration",
    "rust_tool_definition_factory_call",
    "rust_json_tools_list",
];

const SKIP_DIRS: &[&str] = &[
    "$recycle.bin",
    ".cargo",
    ".git",
    ".hg",
    ".svn",
    ".tox",
    ".venv",
    "3rd-github",
    "3rd_party",
    "bin",
    "build",
    "coverage",
    "deps",
    "dist",
    "env",
    "external",
    "node_modules",
    "out",
    "site-packages",
    "submodules",
    "system volume information",
    "target",
    "tmp",
    "vendor",
    "vendors",
    "venv",
];

const TOOL_TRAITS: &[&str] = &["Tool", "ToolExecutor", "McpTool"];
const TOOL_TYPES: &[&str] = &[
    "Tool",
    "ToolDefinition",
    "ToolInfo",
    "ToolMetadata",
    "ToolSpec",
    "McpTool",
];
const NAME_KEYS: &[&str] = &["name", "tool_name", "id"];
const DESCRIPTION_KEYS: &[&str] = &[
    "description",
    "tool_description",
    "full_desc",
    "short_desc",
    "desc",
    "summary",
];
const REGISTER_METHODS: &[&str] = &[
    "register",
    "register_tool",
    "add_tool",
    "addtool",
    "tool",
    "route_tool",
];
const EXECUTE_NAMES: &[&str] = &["execute", "call", "handle", "run"];

#[derive(Clone, Debug)]
struct Config {
    project_dir: PathBuf,
    max_file_size_mb: f64,
    include_tests: bool,
    max_rust_files_per_project: usize,
}

#[derive(Clone, Debug)]
struct SourceFile {
    rel_path: String,
    text: String,
}

#[derive(Clone, Debug)]
struct ImplContext {
    key: String,
    trait_name: Option<String>,
    tool_router: bool,
    tool_handler: bool,
}

#[derive(Clone, Debug)]
struct FunctionInfo {
    name: String,
    signature: String,
    return_type: Option<String>,
    description: Option<String>,
    tool_name: Option<String>,
    file_path: String,
    line: usize,
    end_line: usize,
    impl_key: Option<String>,
    impl_trait: Option<String>,
    impl_tool_router: bool,
    impl_tool_handler: bool,
    static_return: Option<String>,
    has_tool_attribute: bool,
}

#[derive(Clone, Debug)]
struct ToolRecord {
    server_name: String,
    tool_name: String,
    description: Option<String>,
    signature: Option<String>,
    return_type: Option<String>,
    file_path: String,
    line: usize,
    end_line: usize,
    pattern: String,
    confidence: String,
}

#[derive(Default)]
struct Stats {
    parser_backend: String,
    rust_files_seen: usize,
    parsed_files: usize,
    skipped_large_files: usize,
    skipped_file_limit_files: usize,
    decode_fallback_files: usize,
    decode_failure_count: usize,
    syntax_error_file_count: usize,
    parse_failure_count: usize,
    file_limit_reached: bool,
}

impl Stats {
    fn new() -> Self {
        Self {
            parser_backend: PARSER_BACKEND.to_string(),
            ..Default::default()
        }
    }

    fn to_json(&self) -> Value {
        json!({
            "parser_backend": self.parser_backend,
            "rust_files_seen": self.rust_files_seen,
            "parsed_files": self.parsed_files,
            "skipped_large_files": self.skipped_large_files,
            "skipped_file_limit_files": self.skipped_file_limit_files,
            "decode_fallback_files": self.decode_fallback_files,
            "decode_failure_count": self.decode_failure_count,
            "syntax_error_file_count": self.syntax_error_file_count,
            "parse_failure_count": self.parse_failure_count,
            "file_limit_reached": self.file_limit_reached,
        })
    }
}

struct Analyzer {
    root: PathBuf,
    server_name: String,
    config: Config,
    stats: Stats,
    failures: Vec<Value>,
    files: Vec<SourceFile>,
    functions: Vec<FunctionInfo>,
    functions_by_name: HashMap<String, Vec<FunctionInfo>>,
    global_strings: HashMap<String, String>,
    records: Vec<ToolRecord>,
}

impl Analyzer {
    fn new(config: Config) -> Self {
        let root = config
            .project_dir
            .canonicalize()
            .unwrap_or_else(|_| config.project_dir.clone());
        let server_name = root
            .file_name()
            .and_then(|value| value.to_str())
            .unwrap_or("unknown_server")
            .to_string();
        Self {
            root,
            server_name,
            config,
            stats: Stats::new(),
            failures: Vec::new(),
            files: Vec::new(),
            functions: Vec::new(),
            functions_by_name: HashMap::new(),
            global_strings: HashMap::new(),
            records: Vec::new(),
        }
    }

    fn analyze(mut self) -> Value {
        let paths = self.discover_files();
        self.stats.rust_files_seen = paths.0;
        self.stats.file_limit_reached = paths.2;
        self.stats.skipped_file_limit_files = paths.1;

        for path in paths.3 {
            if let Some(file) = self.load_source(&path) {
                self.collect_file(&file);
                self.files.push(file);
            }
        }

        self.extract_trait_tools();
        let files = self.files.clone();
        for file in &files {
            self.scan_file(file);
        }

        let raw_tool_count = self.records.len();
        let tools = self.deduplicate();
        let pattern_counts = self.pattern_counts();
        let tool_values: Vec<Value> = tools.iter().map(ToolRecord::to_json).collect();

        json!({
            "schema_version": 3,
            "parser_backend": PARSER_BACKEND,
            "server_name": self.server_name,
            "project_path": slash_path(&self.root),
            "language": LANGUAGE,
            "tools": { LANGUAGE: tool_values },
            "raw_tool_counts": { LANGUAGE: raw_tool_count },
            "pattern_counts_raw": { LANGUAGE: pattern_counts },
            "stats": { LANGUAGE: self.stats.to_json() },
            "failures": self.failures,
            "pattern_names": PATTERN_NAMES,
        })
    }

    fn discover_files(&self) -> (usize, usize, bool, Vec<PathBuf>) {
        let mut all = Vec::new();
        let max_depth = usize::MAX;
        for entry in WalkDir::new(&self.root)
            .follow_links(false)
            .max_depth(max_depth)
            .into_iter()
            .filter_entry(|entry| {
                if entry.file_type().is_dir() {
                    let name = entry.file_name().to_string_lossy().to_ascii_lowercase();
                    if SKIP_DIRS.contains(&name.as_str()) {
                        return false;
                    }
                    if !self.config.include_tests && name == "tests" {
                        return false;
                    }
                }
                true
            })
        {
            let Ok(entry) = entry else {
                continue;
            };
            if !entry.file_type().is_file() {
                continue;
            }
            let name = entry.file_name().to_string_lossy().to_ascii_lowercase();
            if !name.ends_with(".rs") {
                continue;
            }
            if !self.config.include_tests && (name.ends_with("_test.rs") || name == "tests.rs") {
                continue;
            }
            all.push(entry.into_path());
        }
        all.sort_by_key(|path| slash_path(path).to_ascii_lowercase());
        let total = all.len();
        let limit = self.config.max_rust_files_per_project;
        let skipped = if limit > 0 && total > limit {
            total - limit
        } else {
            0
        };
        let limited = limit > 0 && total > limit;
        if limited {
            all.truncate(limit);
        }
        (total, skipped, limited, all)
    }

    fn load_source(&mut self, path: &Path) -> Option<SourceFile> {
        let rel_path = relative_path(&self.root, path);
        let raw = match fs::read(path) {
            Ok(value) => value,
            Err(error) => {
                self.fail(&rel_path, "read", &error.to_string());
                return None;
            }
        };
        let max_bytes = (self.config.max_file_size_mb * 1024.0 * 1024.0) as usize;
        if raw.len() > max_bytes {
            self.stats.skipped_large_files += 1;
            return None;
        }
        let (text, fallback) = match decode_source(&raw) {
            Ok(value) => value,
            Err(error) => {
                self.stats.decode_failure_count += 1;
                self.fail(&rel_path, "decode", &error);
                return None;
            }
        };
        if fallback {
            self.stats.decode_fallback_files += 1;
        }
        if let Err(error) = syn::parse_file(&text) {
            self.stats.parse_failure_count += 1;
            self.stats.syntax_error_file_count += 1;
            self.fail(&rel_path, "parse", &error.to_string());
            return None;
        }
        self.stats.parsed_files += 1;
        Some(SourceFile { rel_path, text })
    }

    fn collect_file(&mut self, file: &SourceFile) {
        let Ok(ast) = syn::parse_file(&file.text) else {
            return;
        };
        let mut constants = Vec::new();
        collect_constants(&ast, &mut constants);
        for item in constants {
            if let Some(value) = eval_string_expr(&item.expr, &self.global_strings, &HashMap::new())
            {
                self.global_strings.insert(item.name, value);
            }
        }

        let mut collector = FunctionCollector::new(file, &self.global_strings);
        collector.visit_file(&ast);
        for function in collector.functions {
            if function.has_tool_attribute {
                let pattern = if function.impl_tool_router {
                    "rust_rmcp_tool_router"
                } else if function.impl_tool_handler {
                    "rust_rmcp_tool_handler"
                } else if function.description.is_some() {
                    "rust_tool_attribute"
                } else {
                    "rust_tool_attribute_doc"
                };
                self.records.push(ToolRecord::from_function(
                    &self.server_name,
                    &function,
                    pattern,
                    "high",
                ));
            }
            self.functions_by_name
                .entry(function.name.clone())
                .or_default()
                .push(function.clone());
            self.functions.push(function);
        }
    }

    fn scan_file(&mut self, file: &SourceFile) {
        let Ok(ast) = syn::parse_file(&file.text) else {
            return;
        };
        let mut scanner = FileScanner {
            analyzer: self,
            file,
            impl_stack: Vec::new(),
            function_stack: Vec::new(),
        };
        scanner.visit_file(&ast);
    }

    fn extract_trait_tools(&mut self) {
        let mut groups: HashMap<String, Vec<FunctionInfo>> = HashMap::new();
        for function in &self.functions {
            let Some(key) = &function.impl_key else {
                continue;
            };
            if function
                .impl_trait
                .as_deref()
                .map(|value| TOOL_TRAITS.contains(&value))
                .unwrap_or(false)
            {
                groups
                    .entry(key.clone())
                    .or_default()
                    .push(function.clone());
            }
        }

        for methods in groups.values() {
            let Some(name_method) = methods
                .iter()
                .find(|item| item.name == "name" && item.static_return.is_some())
            else {
                continue;
            };
            let execute = EXECUTE_NAMES
                .iter()
                .find_map(|name| methods.iter().find(|item| item.name == *name))
                .unwrap_or(name_method);
            let description = methods
                .iter()
                .find(|item| item.name == "description")
                .and_then(|item| item.static_return.clone())
                .or_else(|| execute.description.clone());
            let record = ToolRecord {
                server_name: self.server_name.clone(),
                tool_name: name_method.static_return.clone().unwrap_or_default(),
                description,
                signature: Some(execute.signature.clone()),
                return_type: execute.return_type.clone(),
                file_path: execute.file_path.clone(),
                line: execute.line,
                end_line: execute.end_line,
                pattern: "rust_tool_trait_impl".to_string(),
                confidence: "high".to_string(),
            };
            if !record.tool_name.is_empty() {
                self.records.push(record);
            }
        }
    }

    fn add_record(&mut self, record: ToolRecord) {
        if !record.tool_name.trim().is_empty() {
            self.records.push(record);
        }
    }

    fn functions_for_name(&self, name: &str) -> &[FunctionInfo] {
        self.functions_by_name
            .get(name)
            .map(Vec::as_slice)
            .unwrap_or(&[])
    }

    fn pattern_counts(&self) -> Map<String, Value> {
        let mut counts: HashMap<String, usize> = HashMap::new();
        for record in &self.records {
            *counts.entry(record.pattern.clone()).or_default() += 1;
        }
        let mut output = Map::new();
        for name in PATTERN_NAMES {
            output.insert(
                (*name).to_string(),
                json!(counts.get(*name).copied().unwrap_or(0)),
            );
        }
        for (name, count) in counts {
            output.entry(name).or_insert(json!(count));
        }
        output
    }

    fn deduplicate(&self) -> Vec<ToolRecord> {
        let mut selected: HashMap<String, (usize, usize)> = HashMap::new();
        let mut output = Vec::new();
        for (index, record) in self.records.iter().enumerate() {
            let key = format!("{}::{}", record.server_name, record.tool_name);
            let score = record.score();
            let replace = selected
                .get(&key)
                .map(|(old_score, _)| score > *old_score)
                .unwrap_or(true);
            if replace {
                selected.insert(key, (score, output.len()));
                output.push(record.clone());
            } else if let Some((_, position)) = selected.get(&key) {
                let _ = index;
                let _ = position;
            }
        }
        output
    }

    fn fail(&mut self, file_path: &str, stage: &str, error: &str) {
        if self.failures.len() >= 200 {
            return;
        }
        self.failures.push(json!({
            "server_name": self.server_name,
            "language": LANGUAGE,
            "file_path": file_path,
            "stage": stage,
            "error_type": "RustParserError",
            "error": error,
        }));
    }
}

impl ToolRecord {
    fn from_function(
        server_name: &str,
        function: &FunctionInfo,
        pattern: &str,
        confidence: &str,
    ) -> Self {
        Self {
            server_name: server_name.to_string(),
            tool_name: function
                .tool_name
                .clone()
                .unwrap_or_else(|| function.name.clone()),
            description: function.description.clone(),
            signature: Some(function.signature.clone()),
            return_type: function.return_type.clone(),
            file_path: function.file_path.clone(),
            line: function.line,
            end_line: function.end_line,
            pattern: pattern.to_string(),
            confidence: confidence.to_string(),
        }
    }

    fn score(&self) -> usize {
        let confidence = match self.confidence.as_str() {
            "high" => 300,
            "medium" => 200,
            _ => 100,
        };
        confidence
            + usize::from(self.description.is_some()) * 20
            + usize::from(self.signature.is_some()) * 10
            + usize::from(self.return_type.is_some()) * 5
    }

    fn to_json(&self) -> Value {
        json!({
            "server_name": self.server_name,
            "tool_name": self.tool_name,
            "description": self.description,
            "signature": self.signature,
            "return": self.return_type,
            "language": LANGUAGE,
            "file_path": self.file_path,
            "line": self.line,
            "end_line": self.end_line,
            "pattern": self.pattern,
            "confidence": self.confidence,
        })
    }
}

struct FunctionCollector<'a> {
    file: &'a SourceFile,
    global_strings: &'a HashMap<String, String>,
    impl_stack: Vec<ImplContext>,
    functions: Vec<FunctionInfo>,
}

impl<'a> FunctionCollector<'a> {
    fn new(file: &'a SourceFile, global_strings: &'a HashMap<String, String>) -> Self {
        Self {
            file,
            global_strings,
            impl_stack: Vec::new(),
            functions: Vec::new(),
        }
    }

    fn add_function(&mut self, attrs: &[Attribute], sig: &syn::Signature, block: &Block) {
        let name = sig.ident.to_string();
        let signature = normalize(&sig.to_token_stream().to_string());
        let description = doc_description(attrs);
        let tool_attr = tool_attribute(attrs);
        let (tool_name, tool_description, has_tool_attribute) = match tool_attr {
            Some((name, description)) => (name, description, true),
            None => (None, None, false),
        };
        let description = tool_description.or(description);
        let line = sig.fn_token.span().start().line.max(1);
        let end_line = block.brace_token.span.close().end().line.max(line);
        let impl_context = self.impl_stack.last().cloned();
        let static_return = block_last_string(block, self.global_strings);
        self.functions.push(FunctionInfo {
            name,
            signature,
            return_type: return_type_text(&sig.output),
            description,
            tool_name,
            file_path: self.file.rel_path.clone(),
            line,
            end_line,
            impl_key: impl_context.as_ref().map(|value| value.key.clone()),
            impl_trait: impl_context
                .as_ref()
                .and_then(|value| value.trait_name.clone()),
            impl_tool_router: impl_context
                .as_ref()
                .map(|value| value.tool_router)
                .unwrap_or(false),
            impl_tool_handler: impl_context
                .as_ref()
                .map(|value| value.tool_handler)
                .unwrap_or(false),
            static_return,
            has_tool_attribute,
        });
    }
}

impl<'ast> Visit<'ast> for FunctionCollector<'_> {
    fn visit_item_impl(&mut self, item: &'ast ItemImpl) {
        let line = item.impl_token.span().start().line;
        let key = format!("{}:{}", self.file.rel_path, line);
        let trait_name = item
            .trait_
            .as_ref()
            .and_then(|(_, path, _)| path.segments.last())
            .map(|segment| segment.ident.to_string());
        let context = ImplContext {
            key,
            trait_name,
            tool_router: has_attribute(&item.attrs, "tool_router"),
            tool_handler: has_attribute(&item.attrs, "tool_handler"),
        };
        self.impl_stack.push(context);
        visit::visit_item_impl(self, item);
        self.impl_stack.pop();
    }

    fn visit_item_fn(&mut self, item: &'ast ItemFn) {
        self.add_function(&item.attrs, &item.sig, &item.block);
        visit::visit_item_fn(self, item);
    }

    fn visit_impl_item_fn(&mut self, item: &'ast ImplItemFn) {
        self.add_function(&item.attrs, &item.sig, &item.block);
        visit::visit_impl_item_fn(self, item);
    }
}

struct FileScanner<'a> {
    analyzer: &'a mut Analyzer,
    file: &'a SourceFile,
    impl_stack: Vec<ImplContext>,
    function_stack: Vec<FunctionInfo>,
}

impl<'ast> Visit<'ast> for FileScanner<'_> {
    fn visit_item_impl(&mut self, item: &'ast ItemImpl) {
        let context = impl_context_from_item(self.file, item);
        self.impl_stack.push(context);
        visit::visit_item_impl(self, item);
        self.impl_stack.pop();
    }

    fn visit_item_fn(&mut self, item: &'ast ItemFn) {
        if let Some(function) =
            self.find_function(&item.sig.ident.to_string(), item.attrs.as_slice())
        {
            let previous = self.function_stack.len();
            self.function_stack.push(function);
            let mut scanner = BodyScanner {
                analyzer: self.analyzer,
                file: self.file,
                function: self.function_stack.last().cloned(),
            };
            scanner.visit_block(&item.block);
            self.function_stack.truncate(previous);
        }
        visit::visit_item_fn(self, item);
    }

    fn visit_impl_item_fn(&mut self, item: &'ast ImplItemFn) {
        if let Some(function) =
            self.find_function(&item.sig.ident.to_string(), item.attrs.as_slice())
        {
            let previous = self.function_stack.len();
            self.function_stack.push(function);
            let mut scanner = BodyScanner {
                analyzer: self.analyzer,
                file: self.file,
                function: self.function_stack.last().cloned(),
            };
            scanner.visit_block(&item.block);
            self.function_stack.truncate(previous);
        }
        visit::visit_impl_item_fn(self, item);
    }
}

impl FileScanner<'_> {
    fn find_function(&self, name: &str, attrs: &[Attribute]) -> Option<FunctionInfo> {
        let candidates = self.analyzer.functions_for_name(name);
        let _ = attrs;
        candidates
            .iter()
            .find(|item| {
                item.file_path == self.file.rel_path
                    && (item.impl_key.as_ref().map(|key| {
                        self.impl_stack
                            .last()
                            .map(|context| &context.key == key)
                            .unwrap_or(false)
                    }) == Some(true)
                        || item.impl_key.is_none())
            })
            .cloned()
            .or_else(|| {
                candidates
                    .iter()
                    .find(|item| item.file_path == self.file.rel_path)
                    .cloned()
            })
    }
}

struct BodyScanner<'a> {
    analyzer: &'a mut Analyzer,
    file: &'a SourceFile,
    function: Option<FunctionInfo>,
}

impl<'ast> Visit<'ast> for BodyScanner<'_> {
    fn visit_expr_struct(&mut self, expr: &'ast ExprStruct) {
        if let Some(record) = self.struct_record(expr) {
            self.analyzer.add_record(record);
        }
        visit::visit_expr_struct(self, expr);
    }

    fn visit_expr_call(&mut self, expr: &'ast ExprCall) {
        for record in self.call_records(expr) {
            self.analyzer.add_record(record);
        }
        visit::visit_expr_call(self, expr);
    }

    fn visit_expr_method_call(&mut self, expr: &'ast ExprMethodCall) {
        for record in self.method_records(expr) {
            self.analyzer.add_record(record);
        }
        visit::visit_expr_method_call(self, expr);
    }

    fn visit_expr_macro(&mut self, expr: &'ast ExprMacro) {
        if path_tail(&expr.mac.path) == "json" {
            for record in self.json_records(expr) {
                self.analyzer.add_record(record);
            }
        } else {
            for record in self.macro_expr_records(expr) {
                self.analyzer.add_record(record);
            }
        }
        visit::visit_expr_macro(self, expr);
    }
}

impl BodyScanner<'_> {
    fn line(&self) -> usize {
        self.function.as_ref().map(|item| item.line).unwrap_or(1)
    }

    fn end_line(&self) -> usize {
        self.function
            .as_ref()
            .map(|item| item.end_line)
            .unwrap_or(self.line())
    }

    fn base_record(
        &self,
        name: String,
        description: Option<String>,
        signature: Option<String>,
        return_type: Option<String>,
        pattern: &str,
        confidence: &str,
    ) -> ToolRecord {
        ToolRecord {
            server_name: self.analyzer.server_name.clone(),
            tool_name: name,
            description,
            signature,
            return_type,
            file_path: self.file.rel_path.clone(),
            line: self.line(),
            end_line: self.end_line(),
            pattern: pattern.to_string(),
            confidence: confidence.to_string(),
        }
    }

    fn local_strings(&self) -> HashMap<String, String> {
        let mut result = HashMap::new();
        if let Some(function) = &self.function {
            let candidates = self.analyzer.functions_for_name(&function.name);
            for item in candidates {
                if item.file_path == function.file_path {
                    if let Some(value) = &item.static_return {
                        result.insert(item.name.clone(), value.clone());
                    }
                }
            }
        }
        result
    }

    fn eval(&self, expr: &Expr) -> Option<String> {
        eval_string_expr(expr, &self.analyzer.global_strings, &self.local_strings())
    }

    fn struct_record(&self, expr: &ExprStruct) -> Option<ToolRecord> {
        let type_name = path_tail(&expr.path);
        if !TOOL_TYPES.contains(&type_name.as_str()) && !type_name.ends_with("ToolDefinition") {
            return None;
        }
        let mut fields: HashMap<String, &Expr> = HashMap::new();
        for field in &expr.fields {
            let Member::Named(name) = &field.member else {
                continue;
            };
            fields.insert(name.to_string(), &field.expr);
        }
        let name_expr = NAME_KEYS.iter().find_map(|key| fields.get(*key).copied())?;
        let name = self.eval(name_expr)?;
        let description = DESCRIPTION_KEYS
            .iter()
            .find_map(|key| fields.get(*key).and_then(|value| self.eval(value)));
        let pattern = if self
            .function
            .as_ref()
            .map(|item| {
                item.name == "list_tools" && item.impl_trait.as_deref() == Some("ServerHandler")
            })
            .unwrap_or(false)
        {
            "rust_server_handler_list_tools"
        } else {
            "rust_tool_definition_struct"
        };
        Some(self.base_record(name, description, None, None, pattern, "low"))
    }

    fn call_records(&self, expr: &ExprCall) -> Vec<ToolRecord> {
        let mut records = Vec::new();
        let function_name = expr_path_tail(&expr.func);
        let args: Vec<&Expr> = expr.args.iter().collect();
        let type_name = expr_constructor_type(&expr.func);
        let local = self.local_strings();

        if function_name == "new"
            && type_name
                .as_deref()
                .map(|value| {
                    TOOL_TYPES.contains(&value)
                        || value.ends_with("Tool")
                        || value.ends_with("ToolDefinition")
                })
                .unwrap_or(false)
            && !args.is_empty()
        {
            if let Some(name) = eval_string_expr(args[0], &self.analyzer.global_strings, &local) {
                let description = args.get(1).and_then(|value| {
                    eval_string_expr(value, &self.analyzer.global_strings, &local)
                });
                records.push(self.base_record(
                    name,
                    description,
                    None,
                    None,
                    "rust_tool_constructor_call",
                    if args.len() > 1 { "medium" } else { "low" },
                ));
            }
        }

        let lowered = function_name.to_ascii_lowercase();
        if lowered.contains("tool") && lowered.contains("definition") && args.len() >= 2 {
            if let Some(name) = eval_string_expr(args[0], &self.analyzer.global_strings, &local) {
                let description = eval_string_expr(args[1], &self.analyzer.global_strings, &local);
                records.push(self.base_record(
                    name,
                    description,
                    None,
                    None,
                    "rust_tool_definition_factory_call",
                    "medium",
                ));
            }
        }
        records
    }

    fn method_records(&self, expr: &ExprMethodCall) -> Vec<ToolRecord> {
        let method = expr.method.to_string();
        if !REGISTER_METHODS.contains(&method.as_str()) {
            return Vec::new();
        }
        let local = self.local_strings();
        let mut records = Vec::new();
        for argument in &expr.args {
            if let Some(record) = self.nested_tool_record(argument, &local) {
                records.push(record);
            }
        }
        records
    }

    fn nested_tool_record(
        &self,
        expr: &Expr,
        local: &HashMap<String, String>,
    ) -> Option<ToolRecord> {
        if let Expr::Call(call) = expr {
            let function_name = expr_path_tail(&call.func);
            let type_name = expr_constructor_type(&call.func);
            let args: Vec<&Expr> = call.args.iter().collect();
            if function_name == "new" && args.first().is_some() {
                if let Some(name) = eval_string_expr(args[0], &self.analyzer.global_strings, local)
                {
                    let description = args.get(1).and_then(|value| {
                        eval_string_expr(value, &self.analyzer.global_strings, local)
                    });
                    if type_name
                        .as_deref()
                        .map(|value| {
                            TOOL_TYPES.contains(&value)
                                || value.ends_with("Tool")
                                || value.ends_with("ToolDefinition")
                        })
                        .unwrap_or(false)
                    {
                        return Some(self.base_record(
                            name,
                            description,
                            None,
                            None,
                            "rust_tool_registry_registration",
                            "high",
                        ));
                    }
                }
            }
        }
        let name = expr_path_tail(expr);
        let candidates = self.analyzer.functions_for_name(&name);
        if candidates.len() == 1 {
            let function = &candidates[0];
            return Some(ToolRecord::from_function(
                &self.analyzer.server_name,
                function,
                "rust_tool_registry_registration",
                "medium",
            ));
        }
        None
    }

    fn json_records(&self, expr: &ExprMacro) -> Vec<ToolRecord> {
        let pairs = token_pairs(&expr.mac.tokens);
        let Some(name) = pairs.get("name").cloned() else {
            return Vec::new();
        };
        let description = pairs.get("description").cloned();
        vec![self.base_record(
            name,
            description,
            None,
            None,
            "rust_json_tools_list",
            "medium",
        )]
    }

    fn macro_expr_records(&self, expr: &ExprMacro) -> Vec<ToolRecord> {
        let parser = Punctuated::<Expr, Token![,]>::parse_terminated;
        let Ok(values) = parser.parse2(expr.mac.tokens.clone()) else {
            return Vec::new();
        };
        let mut records = Vec::new();
        for value in values {
            self.collect_expr_records(&value, &mut records);
        }
        records
    }

    fn collect_expr_records(&self, expr: &Expr, records: &mut Vec<ToolRecord>) {
        match expr {
            Expr::Struct(value) => {
                if let Some(record) = self.struct_record(value) {
                    records.push(record);
                }
            }
            Expr::Call(value) => records.extend(self.call_records(value)),
            Expr::MethodCall(value) => records.extend(self.method_records(value)),
            Expr::Array(value) => {
                for item in &value.elems {
                    self.collect_expr_records(item, records);
                }
            }
            Expr::Tuple(value) => {
                for item in &value.elems {
                    self.collect_expr_records(item, records);
                }
            }
            Expr::Paren(value) => self.collect_expr_records(&value.expr, records),
            Expr::Reference(value) => self.collect_expr_records(&value.expr, records),
            Expr::Block(value) => {
                for stmt in &value.block.stmts {
                    if let syn::Stmt::Expr(item, _) = stmt {
                        self.collect_expr_records(item, records);
                    }
                }
            }
            Expr::Macro(value) => {
                if path_tail(&value.mac.path) == "json" {
                    records.extend(self.json_records(value));
                } else {
                    records.extend(self.macro_expr_records(value));
                }
            }
            _ => {}
        }
    }
}

fn collect_constants(file: &syn::File, output: &mut Vec<ConstantItem>) {
    struct ConstantVisitor<'a> {
        output: &'a mut Vec<ConstantItem>,
    }
    impl<'ast> Visit<'ast> for ConstantVisitor<'_> {
        fn visit_item_const(&mut self, item: &'ast ItemConst) {
            self.output.push(ConstantItem {
                name: item.ident.to_string(),
                expr: (*item.expr).clone(),
            });
            visit::visit_item_const(self, item);
        }
    }
    let mut visitor = ConstantVisitor { output };
    visitor.visit_file(file);
}

#[derive(Clone)]
struct ConstantItem {
    name: String,
    expr: Expr,
}

fn impl_context_from_item(file: &SourceFile, item: &ItemImpl) -> ImplContext {
    let trait_name = item
        .trait_
        .as_ref()
        .and_then(|(_, path, _)| path.segments.last())
        .map(|segment| segment.ident.to_string());
    let line = item.impl_token.span().start().line;
    ImplContext {
        key: format!("{}:{}", file.rel_path, line),
        trait_name,
        tool_router: has_attribute(&item.attrs, "tool_router"),
        tool_handler: has_attribute(&item.attrs, "tool_handler"),
    }
}

fn decode_source(raw: &[u8]) -> Result<(String, bool), String> {
    if raw.starts_with(&[0xff, 0xfe]) {
        let words: Vec<u16> = raw[2..]
            .chunks_exact(2)
            .map(|chunk| u16::from_le_bytes([chunk[0], chunk[1]]))
            .collect();
        return String::from_utf16(&words)
            .map(|value| (value, true))
            .map_err(|error| error.to_string());
    }
    if raw.starts_with(&[0xfe, 0xff]) {
        let words: Vec<u16> = raw[2..]
            .chunks_exact(2)
            .map(|chunk| u16::from_be_bytes([chunk[0], chunk[1]]))
            .collect();
        return String::from_utf16(&words)
            .map(|value| (value, true))
            .map_err(|error| error.to_string());
    }
    String::from_utf8(raw.to_vec())
        .map(|value| (value, false))
        .map_err(|error| error.to_string())
}

fn normalize(value: &str) -> String {
    value.split_whitespace().collect::<Vec<_>>().join(" ")
}

fn slash_path(path: &Path) -> String {
    path.to_string_lossy().replace('\\', "/")
}

fn relative_path(root: &Path, path: &Path) -> String {
    path.strip_prefix(root)
        .map(slash_path)
        .unwrap_or_else(|_| slash_path(path))
}

fn has_attribute(attrs: &[Attribute], wanted: &str) -> bool {
    attrs.iter().any(|attr| {
        attr.path()
            .segments
            .last()
            .map(|segment| segment.ident == wanted)
            .unwrap_or(false)
    })
}

fn doc_description(attrs: &[Attribute]) -> Option<String> {
    let mut lines = Vec::new();
    for attr in attrs {
        if !attr.path().is_ident("doc") {
            continue;
        }
        if let Meta::NameValue(value) = &attr.meta {
            if let Some(text) = expr_string(&value.value) {
                lines.push(text);
            }
        }
    }
    let value = lines.join("\n").trim().to_string();
    (!value.is_empty()).then_some(value)
}

fn tool_attribute(attrs: &[Attribute]) -> Option<(Option<String>, Option<String>)> {
    let attr = attrs.iter().find(|attr| attr.path().is_ident("tool"))?;
    let mut name = None;
    let mut description = None;
    if let Meta::List(list) = &attr.meta {
        let parser = Punctuated::<Expr, Token![,]>::parse_terminated;
        if let Ok(values) = parser.parse2(list.tokens.clone()) {
            for value in values {
                if let Expr::Assign(assign) = value {
                    let key = expr_path_tail(&assign.left);
                    if let Some(text) = expr_string(&assign.right) {
                        if NAME_KEYS.contains(&key.as_str()) {
                            name = Some(text);
                        } else if DESCRIPTION_KEYS.contains(&key.as_str()) {
                            description = Some(text);
                        }
                    }
                } else if description.is_none() {
                    description = expr_string(&value);
                }
            }
        }
    }
    Some((name, description))
}

fn expr_string(expr: &Expr) -> Option<String> {
    match expr {
        Expr::Lit(value) => match &value.lit {
            Lit::Str(value) => Some(value.value()),
            Lit::ByteStr(value) => String::from_utf8(value.value()).ok(),
            _ => None,
        },
        Expr::Paren(value) => expr_string(&value.expr),
        Expr::Reference(value) => expr_string(&value.expr),
        Expr::Unary(value) => expr_string(&value.expr),
        _ => None,
    }
}

fn eval_string_expr(
    expr: &Expr,
    globals: &HashMap<String, String>,
    locals: &HashMap<String, String>,
) -> Option<String> {
    match expr {
        Expr::Lit(_) | Expr::Paren(_) | Expr::Reference(_) | Expr::Unary(_) => expr_string(expr),
        Expr::Path(path) => {
            let name = path_tail(&path.path);
            locals
                .get(&name)
                .cloned()
                .or_else(|| globals.get(&name).cloned())
        }
        Expr::Binary(binary) => {
            if let syn::BinOp::Add(_) = binary.op {
                let left = eval_string_expr(&binary.left, globals, locals)?;
                let right = eval_string_expr(&binary.right, globals, locals)?;
                return Some(format!("{left}{right}"));
            }
            None
        }
        Expr::MethodCall(call) => {
            let method = call.method.to_string();
            if matches!(
                method.as_str(),
                "to_string" | "to_owned" | "into" | "as_str"
            ) {
                eval_string_expr(&call.receiver, globals, locals)
            } else {
                None
            }
        }
        Expr::Call(call) => {
            let function = expr_path_tail(&call.func);
            if matches!(function.as_str(), "from" | "borrowed" | "owned") {
                call.args
                    .first()
                    .and_then(|value| eval_string_expr(value, globals, locals))
            } else {
                None
            }
        }
        Expr::Macro(mac) => {
            let name = path_tail(&mac.mac.path);
            if name == "concat" {
                let parser = Punctuated::<Expr, Token![,]>::parse_terminated;
                parser
                    .parse2(mac.mac.tokens.clone())
                    .ok()
                    .map(|items| {
                        items
                            .iter()
                            .filter_map(|item| eval_string_expr(item, globals, locals))
                            .collect::<Vec<_>>()
                            .join("")
                    })
                    .filter(|value| !value.is_empty())
            } else if name == "stringify" {
                Some(normalize(&mac.mac.tokens.to_string()))
            } else {
                None
            }
        }
        Expr::Block(block) => block.block.stmts.iter().rev().find_map(|stmt| match stmt {
            syn::Stmt::Expr(expr, _) => eval_string_expr(expr, globals, locals),
            _ => None,
        }),
        _ => None,
    }
}

fn block_last_string(block: &Block, globals: &HashMap<String, String>) -> Option<String> {
    let locals = HashMap::new();
    block.stmts.iter().rev().find_map(|stmt| match stmt {
        syn::Stmt::Expr(expr, _) => eval_string_expr(expr, globals, &locals),
        _ => None,
    })
}

fn return_type_text(return_type: &ReturnType) -> Option<String> {
    match return_type {
        ReturnType::Default => None,
        ReturnType::Type(_, value) => Some(normalize(&value.to_token_stream().to_string())),
    }
}

fn path_tail(path: &syn::Path) -> String {
    path.segments
        .last()
        .map(|segment| segment.ident.to_string())
        .unwrap_or_default()
}

fn expr_path_tail(expr: &Expr) -> String {
    match expr {
        Expr::Path(path) => path_tail(&path.path),
        Expr::MethodCall(call) => call.method.to_string(),
        Expr::Paren(value) => expr_path_tail(&value.expr),
        _ => String::new(),
    }
}

fn expr_constructor_type(expr: &Expr) -> Option<String> {
    let Expr::Path(path) = expr else {
        return None;
    };
    let mut segments = path.path.segments.iter();
    let last = segments.next_back()?;
    if last.ident != "new" {
        return None;
    }
    let previous = segments.next_back()?;
    match &previous.arguments {
        PathArguments::None => Some(previous.ident.to_string()),
        _ => Some(previous.ident.to_string()),
    }
}

fn token_pairs(tokens: &proc_macro2::TokenStream) -> HashMap<String, String> {
    fn walk(stream: proc_macro2::TokenStream, result: &mut HashMap<String, String>) {
        let values: Vec<proc_macro2::TokenTree> = stream.into_iter().collect();
        for pair in values.windows(3) {
            let key = match &pair[0] {
                proc_macro2::TokenTree::Literal(value) => {
                    syn::parse_str::<LitStr>(&value.to_string())
                        .ok()
                        .map(|value| value.value())
                }
                proc_macro2::TokenTree::Ident(value) => Some(value.to_string()),
                _ => None,
            };
            let colon = matches!(
                &pair[1],
                proc_macro2::TokenTree::Punct(value) if value.as_char() == ':'
            );
            let value = match &pair[2] {
                proc_macro2::TokenTree::Literal(value) => {
                    syn::parse_str::<LitStr>(&value.to_string())
                        .ok()
                        .map(|value| value.value())
                }
                _ => None,
            };
            if colon {
                if let (Some(key), Some(value)) = (key, value) {
                    result.insert(key, value);
                }
            }
        }
        for token in values {
            if let proc_macro2::TokenTree::Group(group) = token {
                walk(group.stream(), result);
            }
        }
    }
    let mut result = HashMap::new();
    walk(tokens.clone(), &mut result);
    result
}

fn parse_cli() -> Result<Option<Config>, String> {
    let mut args = env::args().skip(1);
    let mut check_deps = false;
    let mut project_dir = None;
    let mut max_file_size_mb = 2.0;
    let mut include_tests = false;
    let mut max_rust_files_per_project = 300usize;

    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--check-deps" => check_deps = true,
            "--project-dir" => {
                project_dir = Some(PathBuf::from(
                    args.next().ok_or("missing --project-dir value")?,
                ))
            }
            "--max-file-size-mb" => {
                max_file_size_mb = args
                    .next()
                    .ok_or("missing --max-file-size-mb value")?
                    .parse()
                    .map_err(|_| "invalid --max-file-size-mb value")?
            }
            "--max-rust-files-per-project" => {
                max_rust_files_per_project = args
                    .next()
                    .ok_or("missing --max-rust-files-per-project value")?
                    .parse()
                    .map_err(|_| "invalid --max-rust-files-per-project value")?
            }
            "--include-tests" => include_tests = true,
            "-h" | "--help" => {
                println!(
                    "Usage: rust_mcp_tool_parser_native --project-dir PATH [--max-file-size-mb N] \
                     [--max-rust-files-per-project N] [--include-tests]"
                );
                return Ok(None);
            }
            value => return Err(format!("unknown argument: {value}")),
        }
    }
    if check_deps {
        println!("{}", json!({"ok": true, "parser": PARSER_BACKEND}));
        return Ok(None);
    }
    let project_dir = project_dir.ok_or("--project-dir is required")?;
    if max_file_size_mb <= 0.0 {
        return Err("--max-file-size-mb must be greater than zero".to_string());
    }
    Ok(Some(Config {
        project_dir,
        max_file_size_mb,
        include_tests,
        max_rust_files_per_project,
    }))
}

fn main() {
    match parse_cli() {
        Ok(Some(config)) => {
            let result = Analyzer::new(config).analyze();
            println!(
                "{}",
                serde_json::to_string(&result).expect("failed to serialize parser result")
            );
        }
        Ok(None) => {}
        Err(error) => {
            eprintln!("{error}");
            std::process::exit(2);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn fixture(name: &str, source: &str) -> PathBuf {
        let stamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let root = env::temp_dir().join(format!("rust_mcp_parser_{name}_{stamp}"));
        let src = root.join("src");
        fs::create_dir_all(&src).unwrap();
        fs::write(src.join("main.rs"), source).unwrap();
        root
    }

    fn analyze_fixture(root: &Path) -> Value {
        Analyzer::new(Config {
            project_dir: root.to_path_buf(),
            max_file_size_mb: 2.0,
            include_tests: false,
            max_rust_files_per_project: 300,
        })
        .analyze()
    }

    fn tool_names(result: &Value) -> Vec<String> {
        result["tools"][LANGUAGE]
            .as_array()
            .unwrap()
            .iter()
            .map(|item| item["tool_name"].as_str().unwrap().to_string())
            .collect()
    }

    #[test]
    fn extracts_rmcp_tool_attributes() {
        let root = fixture(
            "attrs",
            r#"
struct Server;

#[tool_router]
impl Server {
    /// Beta doc description.
    #[tool]
    fn beta(&self) -> String {
        "ok".to_string()
    }

    #[tool(name = "alpha", description = "Alpha desc")]
    async fn run_alpha(&self, value: String) -> Result<String, Error> {
        Ok(value)
    }
}
"#,
        );
        let result = analyze_fixture(&root);
        let names = tool_names(&result);
        assert!(names.contains(&"alpha".to_string()));
        assert!(names.contains(&"beta".to_string()));
        assert_eq!(result["stats"][LANGUAGE]["parse_failure_count"], 0);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn extracts_struct_constructor_json_and_registry_patterns() {
        let root = fixture(
            "patterns",
            r#"
fn list_tools() {
    let _tools = vec![
        ToolDefinition {
            name: "struct_tool".to_string(),
            description: "Struct desc".to_string(),
        },
        Tool::new("ctor_tool", "Ctor desc"),
    ];
    let _payload = serde_json::json!({
        "tools": [
            { "name": "json_tool", "description": "Json desc" }
        ]
    });
    registry.register_tool(Tool::new("registered_tool", "Reg desc"));
}
"#,
        );
        let result = analyze_fixture(&root);
        let names = tool_names(&result);
        assert!(names.contains(&"struct_tool".to_string()));
        assert!(names.contains(&"ctor_tool".to_string()));
        assert!(names.contains(&"json_tool".to_string()));
        assert!(names.contains(&"registered_tool".to_string()));
        fs::remove_dir_all(root).unwrap();
    }
}
