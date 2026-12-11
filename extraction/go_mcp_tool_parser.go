// Go MCP Tool AST Parser
//
// [redacted non-English text]:
//
//	[redacted non-English text] Go MCP Server [redacted non-English text]，[redacted non-English text] Go [redacted non-English text] go/parser、go/ast、go/token
//	[redacted non-English text] MCP Tool [redacted non-English text] Tool Handler / Entry Function。
//
// [redacted non-English text]:
//  1. [redacted non-English text] Go [redacted non-English text]，[redacted non-English text] go [redacted non-English text]；[redacted non-English text]。
//  2. [redacted non-English text]。[redacted non-English text] parser [redacted non-English text]，[redacted non-English text]。
//
// [redacted non-English text]:
//
//	[redacted non-English text] Go parser [redacted non-English text]:
//	  go run G:\go_mcp_tool_parser.go --check-deps
//
//	[redacted non-English text] exe（[redacted non-English text]）:
//	  go build -o G:\go_mcp_tool_parser.exe G:\go_mcp_tool_parser.go
//
//	[redacted non-English text] Go MCP Server [redacted non-English text]:
//	  go run G:\go_mcp_tool_parser.go --project-dir G:\servers\demo
//
//	[redacted non-English text] *_test.go [redacted non-English text]:
//	  go run G:\go_mcp_tool_parser.go --project-dir G:\servers\demo --include-tests
//
// [redacted non-English text]:
//
//	--check-deps
//	   [redacted non-English text] parser [redacted non-English text]，[redacted non-English text]。
//	--project-dir PATH
//	   [redacted non-English text] MCP Server [redacted non-English text]。[redacted non-English text] --check-deps [redacted non-English text]。
//	--max-file-size-mb N
//	   [redacted non-English text] N MB [redacted non-English text] .go [redacted non-English text]。[redacted non-English text] 2。
//	--include-tests
//	   [redacted non-English text] *_test.go；[redacted non-English text]。
//
// [redacted non-English text]:
//
//	[redacted non-English text] stdout [redacted non-English text] JSON [redacted non-English text]，[redacted non-English text] tools.go、stats.go、failures [redacted non-English text]。
package main

import (
	"bytes"
	"encoding/json"
	"flag"
	"fmt"
	"go/ast"
	"go/format"
	"go/parser"
	"go/token"
	"io/fs"
	"os"
	"path/filepath"
	"strconv"
	"strings"
)

const language = "go"
const parserBackend = "go_ast_mcp_v2"

var patternNames = []string{
	"add_tool_new_tool_named_handler",
	"add_tool_new_tool_inline_handler",
	"add_tool_struct_named_handler",
	"add_tool_struct_inline_handler",
	"mcp_add_tool_generic_wrapper",
	"mcp_add_tool_registration",
	"mcp_tool_struct_standalone",
	"mcp_tool_factory_struct",
	"mcp_tool_interface_registration",
	"mcp_json_tool_definition",
	"new_tool_return_inline_handler",
	"new_tool_return_named_handler",
	"new_tool_factory",
	"server_tool_wrapper_named_handler",
	"server_tool_wrapper_inline_handler",
	"server_tool_struct_named_handler",
	"server_tool_struct_inline_handler",
}

var skipDirs = map[string]bool{
	"$recycle.bin":              true,
	".git":                      true,
	".hg":                       true,
	".svn":                      true,
	".tox":                      true,
	".venv":                     true,
	"bin":                       true,
	"build":                     true,
	"coverage":                  true,
	"dist":                      true,
	"env":                       true,
	"node_modules":              true,
	"out":                       true,
	"site-packages":             true,
	"system volume information": true,
	"target":                    true,
	"tmp":                       true,
	"vendor":                    true,
	"venv":                      true,
}

var descriptionCallNames = map[string]bool{
	"Description":         true,
	"WithDescription":     true,
	"WithToolDescription": true,
}

var wrapperCallNames = map[string]bool{
	"NewServerTool":                      true,
	"NewServerToolWithContextHandler":    true,
	"NewServerToolWithRawContextHandler": true,
	"NewServerToolFromHandler":           true,
	"NewTool":                            true,
	"NewToolFromHandler":                 true,
	"NewDynamicTool":                     true,
}

var toolRegistrationCallNames = map[string]bool{
	"AddTool":            true,
	"AddTools":           true,
	"RegisterTool":       true,
	"RegisterTools":      true,
	"AddMCPTool":         true,
	"RegisterMCPTool":    true,
	"AddServerTool":      true,
	"RegisterServerTool": true,
}

var toolNameFieldNames = []string{
	"Name", "ToolName", "name", "toolName", "ID", "Id", "id",
}
var toolDescriptionFieldNames = []string{
	"Description", "ToolDescription", "description", "toolDescription",
	"Desc", "Summary",
}
var toolHandlerFieldNames = []string{
	"Handler", "HandlerFunc", "HandlerFn", "handler", "handlerFunc", "handlerFn",
}

type Failure struct {
	ServerName string  `json:"server_name"`
	Language   string  `json:"language"`
	FilePath   *string `json:"file_path"`
	Stage      string  `json:"stage"`
	ErrorType  string  `json:"error_type"`
	Error      string  `json:"error"`
}

type ToolRecord struct {
	ServerName  string  `json:"server_name"`
	ToolName    string  `json:"tool_name"`
	Description *string `json:"description"`
	Signature   *string `json:"signature"`
	Return      *string `json:"return"`
	Language    string  `json:"language"`
	FilePath    string  `json:"file_path"`
	Line        int     `json:"line"`
	EndLine     int     `json:"end_line"`
	Pattern     string  `json:"pattern"`
	Confidence  string  `json:"confidence"`
}

type Stats struct {
	ParsedFiles       int `json:"parsed_files"`
	SkippedLargeFiles int `json:"skipped_large_files"`
	ParseFailureCount int `json:"parse_failure_count"`
}

type ParserResult struct {
	SchemaVersion    int                       `json:"schema_version"`
	ParserBackend    string                    `json:"parser_backend"`
	ServerName       string                    `json:"server_name"`
	ProjectPath      string                    `json:"project_path"`
	Language         string                    `json:"language"`
	Tools            map[string][]ToolRecord   `json:"tools"`
	RawToolCounts    map[string]int            `json:"raw_tool_counts"`
	PatternCountsRaw map[string]map[string]int `json:"pattern_counts_raw"`
	Stats            map[string]Stats          `json:"stats"`
	Failures         []Failure                 `json:"failures"`
	PatternNames     []string                  `json:"pattern_names"`
}

type GoFile struct {
	Path    string
	RelPath string
	Source  []byte
	File    *ast.File
}

type FuncInfo struct {
	Name          string
	QualifiedName string
	ReceiverType  string
	Signature     string
	ReturnText    *string
	FilePath      string
	Line          int
	EndLine       int
	Doc           *string
	Decl          *ast.FuncDecl
	File          *GoFile
}

type ExprRef struct {
	File *GoFile
	Expr ast.Expr
}

type LocalContext struct {
	Strings map[string]string
	Exprs   map[string]ExprRef
}

type ToolSpec struct {
	Name          string
	Description   *string
	File          *GoFile
	Node          ast.Node
	PatternSource string
}

type HandlerInfo struct {
	Signature  *string
	ReturnText *string
	FilePath   string
	Line       int
	EndLine    int
	Doc        *string
	Inline     bool
}

type Project struct {
	Root                string
	ServerName          string
	Fset                *token.FileSet
	Files               []*GoFile
	Failures            []Failure
	Stats               Stats
	FuncsByName         map[string][]*FuncInfo
	FuncsByQualified    map[string][]*FuncInfo
	GlobalStringsByName map[string][]string
	GlobalExprsByName   map[string][]ExprRef
	LocalContexts       map[*ast.FuncDecl]*LocalContext
}

func main() {
	checkDeps := flag.Bool("check-deps", false, "only check whether the parser can run")
	projectDir := flag.String("project-dir", "", "single MCP Server project directory")
	maxFileSizeMB := flag.Float64("max-file-size-mb", 2, "skip .go files larger than this size")
	includeTests := flag.Bool("include-tests", false, "include *_test.go files")
	flag.Parse()

	if *checkDeps {
		_ = json.NewEncoder(os.Stdout).Encode(map[string]interface{}{
			"ok":      true,
			"parser":  "go/parser",
			"backend": parserBackend,
		})
		return
	}
	if *projectDir == "" {
		failFatal("--project-dir is required unless --check-deps is used")
	}
	if *maxFileSizeMB <= 0 {
		failFatal("--max-file-size-mb must be greater than 0")
	}

	result, err := RunProject(*projectDir, *maxFileSizeMB, *includeTests)
	if err != nil {
		failFatal(err.Error())
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetEscapeHTML(false)
	if err := encoder.Encode(result); err != nil {
		failFatal(err.Error())
	}
}

func failFatal(message string) {
	_, _ = fmt.Fprintln(os.Stderr, message)
	os.Exit(1)
}

func RunProject(projectDir string, maxFileSizeMB float64, includeTests bool) (*ParserResult, error) {
	absRoot, err := filepath.Abs(projectDir)
	if err != nil {
		return nil, err
	}
	project := &Project{
		Root:                absRoot,
		ServerName:          filepath.Base(absRoot),
		Fset:                token.NewFileSet(),
		FuncsByName:         map[string][]*FuncInfo{},
		FuncsByQualified:    map[string][]*FuncInfo{},
		GlobalStringsByName: map[string][]string{},
		GlobalExprsByName:   map[string][]ExprRef{},
		LocalContexts:       map[*ast.FuncDecl]*LocalContext{},
	}

	project.loadFiles(maxFileSizeMB, includeTests)
	project.indexFunctions()
	project.indexGlobals()
	project.indexLocals()
	tools := project.extractTools()
	rawToolCount := len(tools)
	rawPatternCounts := patternCounts(tools)
	tools = deduplicateTools(tools)
	if tools == nil {
		tools = []ToolRecord{}
	}
	if project.Failures == nil {
		project.Failures = []Failure{}
	}

	return &ParserResult{
		SchemaVersion:    1,
		ParserBackend:    parserBackend,
		ServerName:       project.ServerName,
		ProjectPath:      slashPath(absRoot),
		Language:         language,
		Tools:            map[string][]ToolRecord{language: tools},
		RawToolCounts:    map[string]int{language: rawToolCount},
		PatternCountsRaw: map[string]map[string]int{language: rawPatternCounts},
		Stats:            map[string]Stats{language: project.Stats},
		Failures:         project.Failures,
		PatternNames:     patternNames,
	}, nil
}

func (p *Project) loadFiles(maxFileSizeMB float64, includeTests bool) {
	maxBytes := int64(maxFileSizeMB * 1024 * 1024)
	_ = filepath.WalkDir(p.Root, func(path string, entry fs.DirEntry, err error) error {
		if err != nil {
			p.Failures = append(p.Failures, makeFailure(p.ServerName, relOrPath(p.Root, path), "walk", err))
			return nil
		}
		if entry.IsDir() {
			if path != p.Root && skipDirs[strings.ToLower(entry.Name())] {
				return filepath.SkipDir
			}
			return nil
		}
		if !strings.HasSuffix(entry.Name(), ".go") {
			return nil
		}
		if !includeTests && strings.HasSuffix(entry.Name(), "_test.go") {
			return nil
		}
		info, err := entry.Info()
		rel := relOrPath(p.Root, path)
		if err != nil {
			p.Failures = append(p.Failures, makeFailure(p.ServerName, rel, "stat", err))
			return nil
		}
		if info.Size() > maxBytes {
			p.Stats.SkippedLargeFiles++
			return nil
		}
		source, err := os.ReadFile(path)
		if err != nil {
			p.Failures = append(p.Failures, makeFailure(p.ServerName, rel, "read", err))
			return nil
		}
		file, err := parser.ParseFile(p.Fset, path, source, parser.ParseComments)
		if err != nil {
			p.Stats.ParseFailureCount++
			p.Failures = append(p.Failures, makeFailure(p.ServerName, rel, "parse", err))
			return nil
		}
		p.Files = append(p.Files, &GoFile{Path: path, RelPath: rel, Source: source, File: file})
		p.Stats.ParsedFiles++
		return nil
	})
}

func (p *Project) indexFunctions() {
	for _, file := range p.Files {
		for _, decl := range file.File.Decls {
			fn, ok := decl.(*ast.FuncDecl)
			if !ok || fn.Name == nil {
				continue
			}
			name := fn.Name.Name
			qualified := name
			if fn.Recv != nil && len(fn.Recv.List) > 0 {
				recv := receiverTypeName(fn.Recv.List[0].Type)
				if recv != "" {
					qualified = recv + "." + name
				}
			}
			info := &FuncInfo{
				Name:          name,
				QualifiedName: qualified,
				ReceiverType:  receiverTypeNameFromDecl(fn),
				Signature:     funcDeclSignature(p, file, fn),
				ReturnText:    returnText(p, fn.Type),
				FilePath:      file.RelPath,
				Line:          p.line(fn.Pos()),
				EndLine:       p.line(fn.End()),
				Doc:           commentText(fn.Doc),
				Decl:          fn,
				File:          file,
			}
			p.FuncsByName[name] = append(p.FuncsByName[name], info)
			p.FuncsByQualified[qualified] = append(p.FuncsByQualified[qualified], info)
		}
	}
}

func (p *Project) indexGlobals() {
	for _, file := range p.Files {
		for _, decl := range file.File.Decls {
			gen, ok := decl.(*ast.GenDecl)
			if !ok || (gen.Tok != token.CONST && gen.Tok != token.VAR) {
				continue
			}
			for _, spec := range gen.Specs {
				valueSpec, ok := spec.(*ast.ValueSpec)
				if !ok {
					continue
				}
				for i, name := range valueSpec.Names {
					if i >= len(valueSpec.Values) || name == nil {
						continue
					}
					expr := valueSpec.Values[i]
					if value := p.staticString(file, expr, nil, map[string]bool{}); value != nil {
						p.GlobalStringsByName[name.Name] = append(p.GlobalStringsByName[name.Name], *value)
					}
					if expressionMayBeToolOrHandler(expr) {
						p.GlobalExprsByName[name.Name] = append(p.GlobalExprsByName[name.Name], ExprRef{File: file, Expr: expr})
					}
				}
			}
		}
	}
}

func (p *Project) indexLocals() {
	for _, infos := range p.FuncsByName {
		for _, info := range infos {
			if info.Decl == nil || info.Decl.Body == nil {
				continue
			}
			ctx := &LocalContext{Strings: map[string]string{}, Exprs: map[string]ExprRef{}}
			ast.Inspect(info.Decl.Body, func(node ast.Node) bool {
				switch n := node.(type) {
				case *ast.AssignStmt:
					for i, lhs := range n.Lhs {
						if i >= len(n.Rhs) {
							continue
						}
						ident, ok := lhs.(*ast.Ident)
						if !ok || ident.Name == "_" {
							continue
						}
						expr := n.Rhs[i]
						if value := p.staticString(info.File, expr, info.Decl, map[string]bool{}); value != nil {
							ctx.Strings[ident.Name] = *value
						}
						if expressionMayBeToolOrHandler(expr) {
							ctx.Exprs[ident.Name] = ExprRef{File: info.File, Expr: expr}
						}
					}
				case *ast.ValueSpec:
					for i, name := range n.Names {
						if i >= len(n.Values) || name == nil || name.Name == "_" {
							continue
						}
						expr := n.Values[i]
						if value := p.staticString(info.File, expr, info.Decl, map[string]bool{}); value != nil {
							ctx.Strings[name.Name] = *value
						}
						if expressionMayBeToolOrHandler(expr) {
							ctx.Exprs[name.Name] = ExprRef{File: info.File, Expr: expr}
						}
					}
				}
				return true
			})
			p.LocalContexts[info.Decl] = ctx
		}
	}
}

func (p *Project) extractTools() []ToolRecord {
	var tools []ToolRecord
	for _, file := range p.Files {
		for _, decl := range file.File.Decls {
			fn, ok := decl.(*ast.FuncDecl)
			if !ok {
				continue
			}
			if fn.Body == nil {
				continue
			}
			ast.Inspect(fn.Body, func(node ast.Node) bool {
				switch n := node.(type) {
				case *ast.CallExpr:
					if isToolRegistrationCall(n) {
						tools = append(tools, p.extractAddTool(file, fn, n)...)
					} else if isWrapperCall(n) {
						if rec := p.extractWrapperTool(file, fn, n); rec != nil {
							tools = append(tools, *rec)
						}
					}
				case *ast.ReturnStmt:
					if rec := p.extractReturnNewTool(file, fn, n); rec != nil {
						tools = append(tools, *rec)
					}
				case *ast.CompositeLit:
					if isServerToolComposite(n) {
						if rec := p.extractServerToolStruct(file, fn, n); rec != nil {
							tools = append(tools, *rec)
						}
					} else {
						if rec := p.extractJSONToolDefinition(file, fn, n); rec != nil {
							tools = append(tools, *rec)
						}
						if rec := p.extractStandaloneToolStruct(file, fn, n); rec != nil {
							tools = append(tools, *rec)
						}
						if rec := p.extractFactoryToolStruct(file, fn, n); rec != nil {
							tools = append(tools, *rec)
						}
					}
				}
				return true
			})
		}
		for _, decl := range file.File.Decls {
			gen, ok := decl.(*ast.GenDecl)
			if !ok {
				continue
			}
			for _, spec := range gen.Specs {
				valueSpec, ok := spec.(*ast.ValueSpec)
				if !ok {
					continue
				}
				for _, expr := range valueSpec.Values {
					comp, ok := expr.(*ast.CompositeLit)
					if !ok {
						continue
					}
					if isServerToolComposite(comp) {
						if rec := p.extractServerToolStruct(file, nil, comp); rec != nil {
							tools = append(tools, *rec)
						}
					} else {
						if rec := p.extractJSONToolDefinition(file, nil, comp); rec != nil {
							tools = append(tools, *rec)
						}
						if rec := p.extractStandaloneToolStruct(file, nil, comp); rec != nil {
							tools = append(tools, *rec)
						}
						if rec := p.extractFactoryToolStruct(file, nil, comp); rec != nil {
							tools = append(tools, *rec)
						}
					}
				}
			}
		}
	}
	return tools
}

func (p *Project) extractAddTool(file *GoFile, fn *ast.FuncDecl, call *ast.CallExpr) []ToolRecord {
	if len(call.Args) == 0 {
		return nil
	}
	var tool *ToolSpec
	toolArgIndex := -1
	for i, arg := range call.Args {
		if candidate := p.extractToolSpec(file, fn, arg, map[string]bool{}); candidate != nil && candidate.Name != "" {
			tool = candidate
			toolArgIndex = i
			break
		}
	}
	if tool == nil || tool.Name == "" {
		return p.extractGenericRegistration(file, fn, call)
	}
	var handler *HandlerInfo
	for i := toolArgIndex + 1; i < len(call.Args); i++ {
		if candidate := p.resolveHandler(file, fn, call.Args[i], map[string]bool{}); candidate != nil {
			handler = candidate
			break
		}
	}
	if handler == nil {
		for i := len(call.Args) - 1; i >= 0; i-- {
			if i == toolArgIndex {
				continue
			}
			if candidate := p.resolveHandler(file, fn, call.Args[i], map[string]bool{}); candidate != nil {
				handler = candidate
				break
			}
		}
	}
	sourceKind := "new_tool"
	if tool.PatternSource == "tool_struct" {
		sourceKind = "struct"
	}
	handlerKind := "named_handler"
	if handler != nil && handler.Inline {
		handlerKind = "inline_handler"
	}
	confidence := "medium"
	if handler != nil {
		confidence = "high"
	}
	pattern := "add_tool_" + sourceKind + "_" + handlerKind
	if lastCallName(call.Fun) != "AddTool" {
		pattern = "mcp_add_tool_registration"
	}
	return []ToolRecord{p.makeRecord(tool, handler, fn, pattern, confidence)}
}

type FunctionCallSite struct {
	File *GoFile
	Fn   *ast.FuncDecl
	Call *ast.CallExpr
}

func (p *Project) extractGenericRegistration(
	file *GoFile,
	fn *ast.FuncDecl,
	call *ast.CallExpr,
) []ToolRecord {
	toolArgIndex := -1
	for _, arg := range call.Args {
		comp := toolCompositeFromExpr(arg)
		if comp == nil {
			continue
		}
		fields := keyedFields(comp)
		nameParam := identName(firstField(fields, toolNameFieldNames))
		descParam := identName(firstField(fields, toolDescriptionFieldNames))
		if nameParam == "" {
			continue
		}
		nameIndex := parameterIndex(fn, nameParam)
		descIndex := parameterIndex(fn, descParam)
		if nameIndex < 0 {
			continue
		}

		for i, candidate := range call.Args {
			if toolCompositeFromExpr(candidate) != nil {
				toolArgIndex = i
				break
			}
		}

		var handlerIndexes []int
		for _, fieldName := range toolHandlerFieldNames {
			if index := parameterIndex(fn, identName(fields[fieldName])); index >= 0 {
				handlerIndexes = append(handlerIndexes, index)
			}
		}
		if toolArgIndex >= 0 {
			for _, candidate := range call.Args[toolArgIndex+1:] {
				handlerIndexes = append(handlerIndexes, parameterIndexesInExpr(fn, candidate)...)
			}
		}
		handlerIndexes = uniqueIndexes(handlerIndexes)

		var records []ToolRecord
		for _, site := range p.functionCallSites(fn.Name.Name, call) {
			if nameIndex >= len(site.Call.Args) {
				continue
			}
			name := p.staticString(site.File, site.Call.Args[nameIndex], site.Fn, map[string]bool{})
			if name == nil || *name == "" {
				continue
			}
			var description *string
			if descIndex >= 0 && descIndex < len(site.Call.Args) {
				description = p.descriptionFromExpr(
					site.File,
					site.Call.Args[descIndex],
					site.Fn,
				)
			}
			tool := &ToolSpec{
				Name:          *name,
				Description:   description,
				File:          site.File,
				Node:          site.Call,
				PatternSource: "generic_registration",
			}
			var handler *HandlerInfo
			for _, index := range handlerIndexes {
				if index >= len(site.Call.Args) {
					continue
				}
				handler = p.resolveHandler(
					site.File,
					site.Fn,
					site.Call.Args[index],
					map[string]bool{},
				)
				if handler != nil {
					break
				}
			}
			confidence := "medium"
			if handler != nil {
				confidence = "high"
			}
			records = append(records, p.makeRecord(
				tool,
				handler,
				site.Fn,
				"mcp_add_tool_generic_wrapper",
				confidence,
			))
		}
		if len(records) > 0 {
			return records
		}
	}
	return nil
}

func (p *Project) functionCallSites(name string, skip *ast.CallExpr) []FunctionCallSite {
	var sites []FunctionCallSite
	for _, file := range p.Files {
		for _, decl := range file.File.Decls {
			fn, ok := decl.(*ast.FuncDecl)
			if !ok || fn.Body == nil {
				continue
			}
			ast.Inspect(fn.Body, func(node ast.Node) bool {
				call, ok := node.(*ast.CallExpr)
				if !ok || call == skip || lastCallName(call.Fun) != name {
					return true
				}
				sites = append(sites, FunctionCallSite{
					File: file,
					Fn:   fn,
					Call: call,
				})
				return true
			})
		}
	}
	return sites
}

func parameterIndex(fn *ast.FuncDecl, name string) int {
	if fn == nil || fn.Type == nil || fn.Type.Params == nil || name == "" {
		return -1
	}
	index := 0
	for _, field := range fn.Type.Params.List {
		if len(field.Names) == 0 {
			index++
			continue
		}
		for _, fieldName := range field.Names {
			if fieldName != nil && fieldName.Name == name {
				return index
			}
			index++
		}
	}
	return -1
}

func parameterIndexesInExpr(fn *ast.FuncDecl, expr ast.Expr) []int {
	if fn == nil || expr == nil {
		return nil
	}
	var indexes []int
	ast.Inspect(expr, func(node ast.Node) bool {
		ident, ok := node.(*ast.Ident)
		if !ok || ident == nil {
			return true
		}
		if index := parameterIndex(fn, ident.Name); index >= 0 {
			indexes = append(indexes, index)
		}
		return true
	})
	return uniqueIndexes(indexes)
}

func uniqueIndexes(values []int) []int {
	if len(values) < 2 {
		return values
	}
	seen := map[int]bool{}
	result := make([]int, 0, len(values))
	for _, value := range values {
		if seen[value] {
			continue
		}
		seen[value] = true
		result = append(result, value)
	}
	return result
}

func identName(expr ast.Expr) string {
	expr = unwrapExpr(expr)
	ident, ok := expr.(*ast.Ident)
	if !ok || ident == nil {
		return ""
	}
	return ident.Name
}

func firstField(fields map[string]ast.Expr, names []string) ast.Expr {
	for _, name := range names {
		if expr := fields[name]; expr != nil {
			return expr
		}
	}
	return nil
}

func toolCompositeFromExpr(expr ast.Expr) *ast.CompositeLit {
	expr = unwrapExpr(expr)
	if unary, ok := expr.(*ast.UnaryExpr); ok && unary.Op == token.AND {
		expr = unwrapExpr(unary.X)
	}
	comp, ok := expr.(*ast.CompositeLit)
	if !ok || !isToolDefinitionComposite(comp) {
		return nil
	}
	return comp
}

func (p *Project) extractReturnNewTool(file *GoFile, fn *ast.FuncDecl, stmt *ast.ReturnStmt) *ToolRecord {
	if len(stmt.Results) == 0 {
		return nil
	}
	call, ok := stmt.Results[0].(*ast.CallExpr)
	if !ok || !isMCPNewToolCall(call) {
		return nil
	}
	tool := p.extractNewToolCall(file, fn, call)
	if tool == nil || tool.Name == "" {
		return nil
	}
	var handler *HandlerInfo
	if len(stmt.Results) >= 2 {
		handler = p.resolveHandler(file, fn, stmt.Results[1], map[string]bool{})
	}
	if handler != nil {
		handlerKind := "named_handler"
		if handler.Inline {
			handlerKind = "inline_handler"
		}
		return ptrRecord(p.makeRecord(tool, handler, fn, "new_tool_return_"+handlerKind, "medium"))
	}
	return ptrRecord(p.makeRecord(tool, nil, fn, "new_tool_factory", "low"))
}

func (p *Project) extractWrapperTool(file *GoFile, fn *ast.FuncDecl, call *ast.CallExpr) *ToolRecord {
	if isMCPNewToolCall(call) {
		return nil
	}
	var tool *ToolSpec
	for _, arg := range call.Args {
		if candidate := p.extractToolSpec(file, fn, arg, map[string]bool{}); candidate != nil && candidate.Name != "" {
			tool = candidate
			break
		}
	}
	if tool == nil {
		return nil
	}
	var handler *HandlerInfo
	for i := len(call.Args) - 1; i >= 0; i-- {
		if candidate := p.resolveHandler(file, fn, call.Args[i], map[string]bool{}); candidate != nil {
			handler = candidate
			break
		}
	}
	handlerKind := "named_handler"
	if handler != nil && handler.Inline {
		handlerKind = "inline_handler"
	}
	confidence := "medium"
	if handler != nil {
		confidence = "high"
	}
	return ptrRecord(p.makeRecord(tool, handler, fn, "server_tool_wrapper_"+handlerKind, confidence))
}

func (p *Project) extractServerToolStruct(file *GoFile, fn *ast.FuncDecl, comp *ast.CompositeLit) *ToolRecord {
	fields := keyedFields(comp)
	toolExpr := fields["Tool"]
	if toolExpr == nil {
		return nil
	}
	tool := p.extractToolSpec(file, fn, toolExpr, map[string]bool{})
	if tool == nil || tool.Name == "" {
		return nil
	}
	var handler *HandlerInfo
	for _, field := range []string{"HandlerFunc", "Handler", "HandlerFn"} {
		if expr := fields[field]; expr != nil {
			if candidate := p.resolveHandler(file, fn, expr, map[string]bool{}); candidate != nil {
				handler = candidate
				break
			}
		}
	}
	handlerKind := "named_handler"
	if handler != nil && handler.Inline {
		handlerKind = "inline_handler"
	}
	return ptrRecord(p.makeRecord(tool, handler, fn, "server_tool_struct_"+handlerKind, "medium"))
}

func (p *Project) extractStandaloneToolStruct(
	file *GoFile,
	fn *ast.FuncDecl,
	comp *ast.CompositeLit,
) *ToolRecord {
	if comp == nil || !isToolDefinitionComposite(comp) {
		return nil
	}
	fields := keyedFields(comp)
	name := p.staticString(file, firstField(fields, toolNameFieldNames), fn, map[string]bool{})
	if name == nil || *name == "" {
		return nil
	}
	description := p.descriptionFromField(file, fn, fields, toolDescriptionFieldNames)
	tool := &ToolSpec{
		Name:          *name,
		Description:   description,
		File:          file,
		Node:          comp,
		PatternSource: "standalone_tool_struct",
	}
	handler := p.handlerFromFields(file, fn, fields)
	confidence := "low"
	if handler != nil {
		confidence = "medium"
	}
	return ptrRecord(p.makeRecord(tool, handler, fn, "mcp_tool_struct_standalone", confidence))
}

func (p *Project) extractFactoryToolStruct(
	file *GoFile,
	fn *ast.FuncDecl,
	comp *ast.CompositeLit,
) *ToolRecord {
	if comp == nil {
		return nil
	}
	typeName := exprTypeString(comp.Type)
	if !p.hasToolFactoryMethods(typeName) {
		return nil
	}
	fields := keyedFields(comp)
	name := p.staticString(file, firstField(fields, toolNameFieldNames), fn, map[string]bool{})
	if name == nil || *name == "" {
		return nil
	}
	description := p.descriptionFromField(file, fn, fields, toolDescriptionFieldNames)
	tool := &ToolSpec{
		Name:          *name,
		Description:   description,
		File:          file,
		Node:          comp,
		PatternSource: "factory_struct",
	}
	handler := p.handlerFromFields(file, fn, fields)
	confidence := "medium"
	if handler != nil && description != nil {
		confidence = "high"
	}
	return ptrRecord(p.makeRecord(tool, handler, fn, "mcp_tool_factory_struct", confidence))
}

func (p *Project) hasToolFactoryMethods(typeName string) bool {
	typeName = strings.TrimPrefix(typeName, "*")
	if typeName == "" {
		return false
	}
	for _, method := range []string{"AsMCPTool", "MCPTool", "Tool", "Handler"} {
		if len(p.FuncsByQualified[typeName+"."+method]) > 0 {
			return true
		}
	}
	return false
}

func (p *Project) descriptionFromField(
	file *GoFile,
	fn *ast.FuncDecl,
	fields map[string]ast.Expr,
	names []string,
) *string {
	expr := firstField(fields, names)
	if expr == nil {
		return nil
	}
	return p.descriptionFromExpr(file, expr, fn)
}

func (p *Project) handlerFromFields(
	file *GoFile,
	fn *ast.FuncDecl,
	fields map[string]ast.Expr,
) *HandlerInfo {
	for _, fieldName := range toolHandlerFieldNames {
		expr := fields[fieldName]
		if expr == nil {
			continue
		}
		if handler := p.resolveHandler(file, fn, expr, map[string]bool{}); handler != nil {
			return handler
		}
	}
	return nil
}

func (p *Project) extractJSONToolDefinition(
	file *GoFile,
	fn *ast.FuncDecl,
	comp *ast.CompositeLit,
) *ToolRecord {
	fields := stringKeyedFields(comp)
	if fields == nil {
		return nil
	}
	name := p.staticString(file, fields["name"], fn, map[string]bool{})
	if name == nil || *name == "" {
		return nil
	}
	description := p.descriptionFromExpr(file, fields["description"], fn)
	if description == nil && fields["inputSchema"] == nil {
		return nil
	}
	tool := &ToolSpec{
		Name:          *name,
		Description:   description,
		File:          file,
		Node:          comp,
		PatternSource: "json_tool_definition",
	}
	return ptrRecord(p.makeRecord(
		tool,
		nil,
		fn,
		"mcp_json_tool_definition",
		"medium",
	))
}

func (p *Project) extractToolSpec(file *GoFile, fn *ast.FuncDecl, expr ast.Expr, seen map[string]bool) *ToolSpec {
	expr = unwrapExpr(expr)
	switch n := expr.(type) {
	case *ast.Ident:
		key := file.RelPath + "::" + n.Name
		if seen[key] {
			return nil
		}
		seen[key] = true
		if ref, ok := p.resolveExprRef(file, fn, n.Name); ok {
			return p.extractToolSpec(ref.File, fn, ref.Expr, seen)
		}
	case *ast.CallExpr:
		if isMCPNewToolCall(n) {
			return p.extractNewToolCall(file, fn, n)
		}
	case *ast.CompositeLit:
		typeText := p.nodeString(n.Type)
		if isToolDefinitionComposite(n) {
			fields := keyedFields(n)
			name := p.staticString(file, firstField(fields, toolNameFieldNames), fn, map[string]bool{})
			if name == nil || *name == "" {
				return nil
			}
			description := p.descriptionFromField(file, fn, fields, toolDescriptionFieldNames)
			return &ToolSpec{Name: *name, Description: description, File: file, Node: n, PatternSource: "tool_struct"}
		}
		if strings.HasSuffix(typeText, "ServerTool") {
			fields := keyedFields(n)
			if toolExpr := fields["Tool"]; toolExpr != nil {
				return p.extractToolSpec(file, fn, toolExpr, seen)
			}
		}
	case *ast.UnaryExpr:
		return p.extractToolSpec(file, fn, n.X, seen)
	}
	return nil
}

func (p *Project) extractNewToolCall(file *GoFile, fn *ast.FuncDecl, call *ast.CallExpr) *ToolSpec {
	if len(call.Args) == 0 {
		return nil
	}
	name := p.staticString(file, call.Args[0], fn, map[string]bool{})
	if name == nil || *name == "" {
		return nil
	}
	var description *string
	for _, arg := range call.Args[1:] {
		if value := p.descriptionFromExpr(file, arg, fn); value != nil && *value != "" {
			description = value
			break
		}
	}
	return &ToolSpec{Name: *name, Description: description, File: file, Node: call, PatternSource: "new_tool"}
}

func (p *Project) resolveHandler(file *GoFile, fn *ast.FuncDecl, expr ast.Expr, seen map[string]bool) *HandlerInfo {
	expr = unwrapExpr(expr)
	switch n := expr.(type) {
	case *ast.FuncLit:
		return p.inlineHandler(file, n)
	case *ast.Ident:
		key := file.RelPath + "::" + n.Name
		if !seen[key] {
			seen[key] = true
			if ref, ok := p.resolveExprRef(file, fn, n.Name); ok {
				if handler := p.resolveHandler(ref.File, fn, ref.Expr, seen); handler != nil {
					return handler
				}
			}
		}
		return p.handlerFromFunctionName(n.Name)
	case *ast.SelectorExpr:
		text := p.nodeString(n)
		if fnInfo := p.uniqueFunction(p.FuncsByQualified[text]); fnInfo != nil {
			return handlerFromFunction(fnInfo)
		}
		if fnInfo := p.uniqueFunction(p.FuncsByName[n.Sel.Name]); fnInfo != nil {
			return handlerFromFunction(fnInfo)
		}
		sig := text
		return &HandlerInfo{
			Signature:  &sig,
			ReturnText: nil,
			FilePath:   file.RelPath,
			Line:       p.line(n.Pos()),
			EndLine:    p.line(n.End()),
			Doc:        nil,
			Inline:     false,
		}
	case *ast.UnaryExpr:
		return p.resolveHandler(file, fn, n.X, seen)
	}
	return nil
}

func (p *Project) resolveExprRef(file *GoFile, fn *ast.FuncDecl, name string) (ExprRef, bool) {
	if fn != nil {
		if ctx := p.LocalContexts[fn]; ctx != nil {
			if ref, ok := ctx.Exprs[name]; ok {
				return ref, true
			}
		}
	}
	if refs := p.GlobalExprsByName[name]; len(refs) == 1 {
		return refs[0], true
	}
	return ExprRef{}, false
}

func (p *Project) handlerFromFunctionName(name string) *HandlerInfo {
	if info := p.uniqueFunction(p.FuncsByName[name]); info != nil {
		return handlerFromFunction(info)
	}
	return nil
}

func (p *Project) uniqueFunction(values []*FuncInfo) *FuncInfo {
	if len(values) == 1 {
		return values[0]
	}
	var nonTests []*FuncInfo
	for _, value := range values {
		if !strings.HasSuffix(value.FilePath, "_test.go") {
			nonTests = append(nonTests, value)
		}
	}
	if len(nonTests) == 1 {
		return nonTests[0]
	}
	return nil
}

func (p *Project) inlineHandler(file *GoFile, fn *ast.FuncLit) *HandlerInfo {
	signature := funcLitSignature(p, file, fn)
	return &HandlerInfo{
		Signature:  &signature,
		ReturnText: returnText(p, fn.Type),
		FilePath:   file.RelPath,
		Line:       p.line(fn.Pos()),
		EndLine:    p.line(fn.End()),
		Doc:        nil,
		Inline:     true,
	}
}

func handlerFromFunction(fn *FuncInfo) *HandlerInfo {
	return &HandlerInfo{
		Signature:  &fn.Signature,
		ReturnText: fn.ReturnText,
		FilePath:   fn.FilePath,
		Line:       fn.Line,
		EndLine:    fn.EndLine,
		Doc:        fn.Doc,
		Inline:     false,
	}
}

func (p *Project) makeRecord(tool *ToolSpec, handler *HandlerInfo, fallback *ast.FuncDecl, pattern string, confidence string) ToolRecord {
	description := tool.Description
	if description == nil && handler != nil {
		description = handler.Doc
	}
	var fallbackInfo *FuncInfo
	if fallback != nil {
		fallbackInfo = p.funcInfoForDecl(fallback)
		if description == nil && fallbackInfo != nil {
			description = fallbackInfo.Doc
		}
	}

	var signature *string
	var ret *string
	filePath := tool.File.RelPath
	line := p.line(tool.Node.Pos())
	endLine := p.line(tool.Node.End())
	if handler != nil {
		signature = handler.Signature
		ret = handler.ReturnText
		filePath = handler.FilePath
		line = handler.Line
		endLine = handler.EndLine
	} else if fallbackInfo != nil {
		signature = &fallbackInfo.Signature
		ret = fallbackInfo.ReturnText
		filePath = fallbackInfo.FilePath
		line = fallbackInfo.Line
		endLine = fallbackInfo.EndLine
	}

	return ToolRecord{
		ServerName:  p.ServerName,
		ToolName:    tool.Name,
		Description: description,
		Signature:   signature,
		Return:      ret,
		Language:    language,
		FilePath:    filePath,
		Line:        line,
		EndLine:     endLine,
		Pattern:     pattern,
		Confidence:  confidence,
	}
}

func (p *Project) funcInfoForDecl(decl *ast.FuncDecl) *FuncInfo {
	if decl == nil || decl.Name == nil {
		return nil
	}
	for _, info := range p.FuncsByName[decl.Name.Name] {
		if info.Decl == decl {
			return info
		}
	}
	return nil
}

func (p *Project) staticString(file *GoFile, expr ast.Expr, fn *ast.FuncDecl, seen map[string]bool) *string {
	if expr == nil {
		return nil
	}
	expr = unwrapExpr(expr)
	switch n := expr.(type) {
	case *ast.BasicLit:
		if n.Kind == token.STRING {
			if value, err := strconv.Unquote(n.Value); err == nil {
				return &value
			}
		}
	case *ast.BinaryExpr:
		if n.Op == token.ADD {
			left := p.staticString(file, n.X, fn, seen)
			right := p.staticString(file, n.Y, fn, seen)
			if left != nil && right != nil {
				value := *left + *right
				return &value
			}
		}
	case *ast.Ident:
		key := file.RelPath + "::" + n.Name
		if seen[key] {
			return nil
		}
		seen[key] = true
		if fn != nil {
			if ctx := p.LocalContexts[fn]; ctx != nil {
				if value, ok := ctx.Strings[n.Name]; ok {
					return &value
				}
			}
		}
		if values := p.GlobalStringsByName[n.Name]; len(values) == 1 {
			value := values[0]
			return &value
		}
	case *ast.CallExpr:
		name := lastCallName(n.Fun)
		if descriptionCallNames[name] && len(n.Args) > 0 {
			return p.staticString(file, n.Args[0], fn, seen)
		}
		if (name == "T" || name == "Translate" || name == "MustTranslate" || p.nodeString(n.Fun) == "t") && len(n.Args) > 0 {
			for i := len(n.Args) - 1; i >= 0 && i >= len(n.Args)-2; i-- {
				if value := p.staticString(file, n.Args[i], fn, seen); value != nil {
					return value
				}
			}
		}
	}
	return nil
}

func (p *Project) descriptionFromExpr(file *GoFile, expr ast.Expr, fn *ast.FuncDecl) *string {
	if expr == nil {
		return nil
	}
	if value := p.staticString(file, expr, fn, map[string]bool{}); value != nil {
		return value
	}
	var result *string
	ast.Inspect(expr, func(node ast.Node) bool {
		if result != nil {
			return false
		}
		call, ok := node.(*ast.CallExpr)
		if !ok || !descriptionCallNames[lastCallName(call.Fun)] || len(call.Args) == 0 {
			return true
		}
		result = p.staticString(file, call.Args[0], fn, map[string]bool{})
		return result == nil
	})
	return result
}

func keyedFields(comp *ast.CompositeLit) map[string]ast.Expr {
	fields := map[string]ast.Expr{}
	for _, elt := range comp.Elts {
		kv, ok := elt.(*ast.KeyValueExpr)
		if !ok {
			continue
		}
		if key, ok := kv.Key.(*ast.Ident); ok {
			fields[key.Name] = kv.Value
		}
	}
	return fields
}

func stringKeyedFields(comp *ast.CompositeLit) map[string]ast.Expr {
	if comp == nil {
		return nil
	}
	fields := map[string]ast.Expr{}
	for _, elt := range comp.Elts {
		kv, ok := elt.(*ast.KeyValueExpr)
		if !ok {
			continue
		}
		switch key := kv.Key.(type) {
		case *ast.Ident:
			fields[key.Name] = kv.Value
		case *ast.BasicLit:
			if key.Kind != token.STRING {
				continue
			}
			value, err := strconv.Unquote(key.Value)
			if err == nil {
				fields[value] = kv.Value
			}
		}
	}
	return fields
}

func expressionMayBeToolOrHandler(expr ast.Expr) bool {
	expr = unwrapExpr(expr)
	switch n := expr.(type) {
	case *ast.FuncLit:
		return true
	case *ast.CallExpr:
		return isMCPNewToolCall(n) || isWrapperCall(n)
	case *ast.CompositeLit:
		text := exprTypeString(n.Type)
		return isToolDefinitionComposite(n) || strings.HasSuffix(text, "ServerTool")
	case *ast.UnaryExpr:
		return expressionMayBeToolOrHandler(n.X)
	}
	return false
}

func isToolRegistrationCall(call *ast.CallExpr) bool {
	if call == nil {
		return false
	}
	return toolRegistrationCallNames[lastCallName(call.Fun)]
}

func isMCPNewToolCall(call *ast.CallExpr) bool {
	return lastCallName(call.Fun) == "NewTool" && isSelector(call.Fun)
}

func isWrapperCall(call *ast.CallExpr) bool {
	name := lastCallName(call.Fun)
	if !wrapperCallNames[name] {
		return false
	}
	if name == "NewTool" && isSelector(call.Fun) {
		return false
	}
	return true
}

func isServerToolComposite(comp *ast.CompositeLit) bool {
	return strings.HasSuffix(exprTypeString(comp.Type), "ServerTool")
}

func isToolDefinitionComposite(comp *ast.CompositeLit) bool {
	if comp == nil {
		return false
	}
	text := exprTypeString(comp.Type)
	last := text
	if index := strings.LastIndex(last, "."); index >= 0 {
		last = last[index+1:]
	}
	switch last {
	case "Tool", "ToolDefinition", "ToolSpec", "ToolInfo", "ToolMetadata":
		return true
	}
	return strings.HasSuffix(last, "MCPTool")
}

func isSelector(expr ast.Expr) bool {
	_, ok := unwrapExpr(expr).(*ast.SelectorExpr)
	return ok
}

func lastCallName(expr ast.Expr) string {
	expr = unwrapExpr(expr)
	switch n := expr.(type) {
	case *ast.Ident:
		return n.Name
	case *ast.SelectorExpr:
		return n.Sel.Name
	case *ast.IndexExpr:
		return lastCallName(n.X)
	case *ast.IndexListExpr:
		return lastCallName(n.X)
	}
	return ""
}

func unwrapExpr(expr ast.Expr) ast.Expr {
	for {
		switch n := expr.(type) {
		case *ast.ParenExpr:
			expr = n.X
		default:
			return expr
		}
	}
}

func ptrRecord(record ToolRecord) *ToolRecord {
	return &record
}

func receiverTypeName(expr ast.Expr) string {
	expr = unwrapExpr(expr)
	if star, ok := expr.(*ast.StarExpr); ok {
		expr = unwrapExpr(star.X)
	}
	switch n := expr.(type) {
	case *ast.Ident:
		return n.Name
	case *ast.SelectorExpr:
		return n.Sel.Name
	}
	return ""
}

func receiverTypeNameFromDecl(fn *ast.FuncDecl) string {
	if fn == nil || fn.Recv == nil || len(fn.Recv.List) == 0 {
		return ""
	}
	return receiverTypeName(fn.Recv.List[0].Type)
}

func funcDeclSignature(p *Project, file *GoFile, fn *ast.FuncDecl) string {
	if fn.Body != nil {
		return p.sourcePrefix(file, fn.Pos(), fn.Body.Lbrace)
	}
	return "func " + fn.Name.Name + strings.TrimPrefix(p.nodeString(fn.Type), "func")
}

func funcLitSignature(p *Project, file *GoFile, fn *ast.FuncLit) string {
	if fn.Body != nil {
		return p.sourcePrefix(file, fn.Pos(), fn.Body.Lbrace)
	}
	return p.nodeString(fn.Type)
}

func (p *Project) sourcePrefix(file *GoFile, start token.Pos, end token.Pos) string {
	startPos := p.Fset.Position(start)
	endPos := p.Fset.Position(end)
	if startPos.Offset >= 0 && endPos.Offset >= startPos.Offset && endPos.Offset <= len(file.Source) {
		return normalizeWhitespace(string(file.Source[startPos.Offset:endPos.Offset]))
	}
	return ""
}

func returnText(p *Project, fnType *ast.FuncType) *string {
	if fnType == nil || fnType.Results == nil || len(fnType.Results.List) == 0 {
		return nil
	}
	parts := make([]string, 0, len(fnType.Results.List))
	for _, field := range fnType.Results.List {
		typeText := p.nodeString(field.Type)
		if typeText == "" {
			continue
		}
		if len(field.Names) == 0 {
			parts = append(parts, typeText)
			continue
		}
		names := make([]string, 0, len(field.Names))
		for _, name := range field.Names {
			if name != nil && name.Name != "" {
				names = append(names, name.Name)
			}
		}
		if len(names) == 0 {
			parts = append(parts, typeText)
		} else {
			parts = append(parts, strings.Join(names, ", ")+" "+typeText)
		}
	}
	if len(parts) == 0 {
		return nil
	}
	value := strings.Join(parts, ", ")
	if len(parts) > 1 || len(fnType.Results.List[0].Names) > 0 {
		value = "(" + value + ")"
	}
	if value == "" {
		return nil
	}
	return &value
}

func (p *Project) nodeString(node any) string {
	if node == nil {
		return ""
	}
	var buf bytes.Buffer
	if err := format.Node(&buf, p.Fset, node); err != nil {
		return ""
	}
	return normalizeWhitespace(buf.String())
}

func exprTypeString(expr ast.Expr) string {
	if expr == nil {
		return ""
	}
	expr = unwrapExpr(expr)
	switch n := expr.(type) {
	case *ast.Ident:
		return n.Name
	case *ast.SelectorExpr:
		prefix := exprTypeString(n.X)
		if prefix == "" {
			return n.Sel.Name
		}
		return prefix + "." + n.Sel.Name
	case *ast.StarExpr:
		return exprTypeString(n.X)
	case *ast.IndexExpr:
		return exprTypeString(n.X)
	case *ast.IndexListExpr:
		return exprTypeString(n.X)
	case *ast.ArrayType:
		return "[]" + exprTypeString(n.Elt)
	}
	return ""
}

func commentText(group *ast.CommentGroup) *string {
	if group == nil {
		return nil
	}
	text := strings.TrimSpace(group.Text())
	if text == "" {
		return nil
	}
	return &text
}

func (p *Project) line(pos token.Pos) int {
	if !pos.IsValid() {
		return 0
	}
	return p.Fset.Position(pos).Line
}

func normalizeWhitespace(text string) string {
	return strings.Join(strings.Fields(strings.TrimSpace(text)), " ")
}

func patternCounts(tools []ToolRecord) map[string]int {
	counts := map[string]int{}
	for _, pattern := range patternNames {
		counts[pattern] = 0
	}
	for _, tool := range tools {
		counts[tool.Pattern]++
	}
	return counts
}

func deduplicateTools(tools []ToolRecord) []ToolRecord {
	byKey := map[string]ToolRecord{}
	order := []string{}
	for _, tool := range tools {
		key := tool.ServerName + "::" + strings.ToLower(strings.TrimSpace(tool.ToolName))
		existing, ok := byKey[key]
		if !ok {
			byKey[key] = tool
			order = append(order, key)
			continue
		}
		if existing.Description == nil && tool.Description != nil {
			byKey[key] = tool
			continue
		}
		if confidenceRank(tool.Confidence) > confidenceRank(existing.Confidence) {
			byKey[key] = tool
		}
	}
	result := make([]ToolRecord, 0, len(order))
	for _, key := range order {
		result = append(result, byKey[key])
	}
	return result
}

func confidenceRank(value string) int {
	switch value {
	case "high":
		return 3
	case "medium":
		return 2
	case "low":
		return 1
	default:
		return 0
	}
}

func makeFailure(serverName string, filePath string, stage string, err error) Failure {
	path := filePath
	return Failure{
		ServerName: serverName,
		Language:   language,
		FilePath:   &path,
		Stage:      stage,
		ErrorType:  fmt.Sprintf("%T", err),
		Error:      err.Error(),
	}
}

func relOrPath(root string, path string) string {
	rel, err := filepath.Rel(root, path)
	if err != nil {
		return slashPath(path)
	}
	return slashPath(rel)
}

func slashPath(path string) string {
	return filepath.ToSlash(path)
}
