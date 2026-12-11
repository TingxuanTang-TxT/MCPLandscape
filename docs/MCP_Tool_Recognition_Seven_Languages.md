<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Content</title></head><link rel="stylesheet" href="/css/all.min.css" /><body><div class="container p-3 file-content markdown-body"><h1 id="mcp-tool-recognition-and-entry-function-resolution">MCP Tool Recognition and Entry-Function Resolution</h1>
<p>This document summarizes the source-code forms, syntax-parsing backends, and entry-function resolution strategies supported by our analyzers for seven programming languages: Python, TypeScript, JavaScript, Go, Rust, Java, and C#. The analyzers recover static tool metadata from declaration and registration constructs and resolve tool bindings to identify the entry functions that implement tool execution. For supported low-level protocol implementations, the analyzers additionally associate tool declarations with name-based call-dispatch branches.</p>
<p>The following tables document the source-code forms and entry-function resolution strategies supported by the current implementation. Each row describes a recognizable source-code form. Because multiple forms may match the same tool, the number of table rows should not be interpreted as the number of independent recognition patterns. The code snippets illustrate representative structural forms: <code>handler</code> denotes a handler function, <code>cfg</code> a configuration object, <code>toolDef</code> a tool definition, <code>Options</code> an options type, and <code>...</code> omitted content.</p>
<h2 id="a1-python">A.1 Python</h2>
<p><strong>Parsing backend.</strong> We use the Python standard-library <code>ast</code> module to analyze function definitions, decorators, call expressions, and conditional dispatch constructs in <code>.py</code> files.</p>
<p>Table A.1. Python tool recognition forms and entry-function resolution strategies.</p>
<table>
<thead>
<tr>
<th>Recognition Form</th>
<th>Representative Source Code</th>
<th>Metadata Sources and Conditions</th>
<th>Entry-Function Resolution Strategy</th>
</tr>
</thead>
<tbody><tr>
<td>Tool decorator</td>
<td><code>@server.tool(name="search", description="...")</code><br /><code>@server.tool()</code><br /><code>@server.tool</code></td>
<td>The name and description are extracted from decorator arguments. If the name is omitted, the function name is used. If the description is absent, the function docstring is used as a fallback.</td>
<td>The decorated synchronous or asynchronous function is identified directly.</td>
</tr>
<tr>
<td>Custom tool decorator</td>
<td><code>@mcp_tool(name="search", description="...")</code><br /><code>@custom_tool(name="search")</code></td>
<td>The final component of the decorator name is <code>mcp_tool</code> or ends with <code>_tool</code>, and the decorator call contains <code>name=</code> or <code>description=</code>. Metadata is extracted from the decorator arguments and the function docstring.</td>
<td>The decorated function is identified directly.</td>
</tr>
<tr>
<td>Tool object with function binding</td>
<td><code>Tool(name="search", description="...", callable=handler)</code></td>
<td>The name and description are extracted from keyword or positional arguments to <code>Tool(...)</code>. Binding fields such as <code>callable</code>, <code>handler</code>, <code>func</code>, and <code>function</code> are recognized.</td>
<td>The analyzer resolves the bound function name, attribute reference, or <code>partial(handler, ...)</code>. Extraction proceeds after the corresponding function definition is located.</td>
</tr>
<tr>
<td>Method-based tool registration</td>
<td><code>server.add_tool(handler, name="search", description="...")</code></td>
<td>The name and description are extracted from keyword or positional arguments to <code>add_tool(...)</code>. Missing metadata is supplemented by the target function name or docstring.</td>
<td>The first positional argument is prioritized for resolution. If no positional argument is available, function-binding keyword arguments are resolved to locate the corresponding function definition.</td>
</tr>
<tr>
<td>Low-level tool listing and call dispatch</td>
<td><code>Tool(...)</code> inside a function decorated with <code>@server.list_tools()</code><br /><code>match</code> or <code>if</code> branches inside a function decorated with <code>@server.call_tool()</code></td>
<td>Names and descriptions are extracted from static <code>Tool(...)</code> expressions in the tool-listing function. Call-dispatch branches are subsequently matched by tool name.</td>
<td>Function calls in the matching branch are resolved. If resolution fails, the analyzer falls back to the <code>call_tool</code> function. If that function is unavailable, the <code>list_tools</code> function is retained.</td>
</tr>
</tbody></table>
<h2 id="a2-typescript">A.2 TypeScript</h2>
<p><strong>Parsing backend.</strong> We use the TypeScript Compiler API to analyze <code>.ts</code>, <code>.tsx</code>, <code>.mts</code>, and <code>.cts</code> files, selecting TS or TSX parsing mode according to the file type.</p>
<p>Table A.2. TypeScript tool recognition forms and entry-function resolution strategies.</p>
<table>
<thead>
<tr>
<th>Recognition Form</th>
<th>Representative Source Code</th>
<th>Metadata Sources and Conditions</th>
<th>Entry-Function Resolution Strategy</th>
</tr>
</thead>
<tbody><tr>
<td><code>registerTool</code> registration (member or direct call)</td>
<td><code>server.registerTool("search", cfg, handler)</code><br /><code>registerTool("search", cfg, async (args) =&gt; { ... })</code></td>
<td>The tool name is extracted from the first argument, and the description is obtained from the registration configuration or other description-bearing arguments.</td>
<td>Inline functions are identified directly. Named handlers are resolved through identifiers, property accesses, import aliases, or <code>.bind(...)</code>.</td>
</tr>
<tr>
<td>Registration using a tool definition object</td>
<td><code>server.registerTool({ name: "search", description: "...", handler })</code><br /><code>server.registerTool(toolDef)</code></td>
<td>The object or object variable supplied as the first argument is parsed to extract the name, description, and function-binding fields.</td>
<td>Handler fields in the object are followed to locate inline or named functions.</td>
</tr>
<tr>
<td>Legacy <code>tool()</code> registration</td>
<td><code>server.tool("search", "...", schema, handler)</code><br />The handler may also be an inline function.</td>
<td>Metadata is obtained from the tool-name argument and from description strings or configuration fields that precede the handler.</td>
<td>Inline functions are identified directly, while named handlers are resolved from the registration arguments.</td>
</tr>
<tr>
<td>Tool definition array</td>
<td><code>const tools = [{ name: "search", description: "...", handler }]</code></td>
<td>Arrays assigned to variables whose names contain <code>tool</code>, <code>definition</code>, <code>catalog</code>, or <code>registry</code> are parsed to recover static tool definitions item by item.</td>
<td>Function-binding fields are resolved for each item. If no handler can be resolved, the tool declaration is retained.</td>
</tr>
<tr>
<td>Individual tool definition object</td>
<td><code>const toolDef = { name: "search", description: "...", handler }</code></td>
<td>For objects whose variable names satisfy the naming criteria, the analyzer extracts the name together with tool-related fields such as the description, handler, or schema.</td>
<td>The entry function is located through the function-binding fields in the object.</td>
</tr>
<tr>
<td>Map of tool definition objects</td>
<td><code>const toolMap = { search: { name: "search", description: "...", handler } }</code></td>
<td>Object maps whose variable names satisfy the naming criteria are traversed. Each nested object must contain a resolvable name field; the outer key is not used as a substitute for that field.</td>
<td>Handler fields are resolved for each nested tool object.</td>
</tr>
<tr>
<td>Static low-level tool listing</td>
<td><code>server.setRequestHandler(ListToolsRequestSchema, () =&gt; ({ tools: [...] }))</code></td>
<td>Tool definitions are extracted item by item from the static <code>tools</code> array. Names and descriptions from the listing handler are used to supplement corresponding call-dispatch records.</td>
<td>If a tool item contains its own handler, the entry function is resolved directly. If only listing metadata is available, the declaration is retained and the entry function is resolved separately through the call-dispatch form.</td>
</tr>
<tr>
<td>Low-level call dispatch (named or inline implementations)</td>
<td>Name-based <code>switch</code> or <code>if</code> branches inside <code>setRequestHandler(CallToolRequestSchema, ...)</code></td>
<td>The tool name is extracted from the dispatch condition, and any available description is obtained from the listing declaration with the same name.</td>
<td>The target function is identified when the matching branch invokes a statically resolvable function.</td>
</tr>
</tbody></table>
<h2 id="a3-javascript">A.3 JavaScript</h2>
<p><strong>Parsing backend.</strong> We use the TypeScript Compiler API to analyze <code>.js</code>, <code>.jsx</code>, <code>.mjs</code>, and <code>.cjs</code> files, selecting JS or JSX parsing mode according to the file type. JavaScript and TypeScript share the same recognition logic but are analyzed separately over their respective source files.</p>
<p>Table A.3. JavaScript tool recognition forms and entry-function resolution strategies.</p>
<table>
<thead>
<tr>
<th>Recognition Form</th>
<th>Representative Source Code</th>
<th>Metadata Sources and Conditions</th>
<th>Entry-Function Resolution Strategy</th>
</tr>
</thead>
<tbody><tr>
<td><code>registerTool</code> registration (member or direct call)</td>
<td><code>server.registerTool("search", cfg, handler)</code><br /><code>registerTool("search", cfg, async (args) =&gt; { ... })</code></td>
<td>The tool name is extracted from the first argument, and the description is obtained from the registration configuration or other description-bearing arguments.</td>
<td>Inline functions are identified directly. Named handlers are resolved through identifiers, property accesses, import aliases, or <code>.bind(...)</code>.</td>
</tr>
<tr>
<td>Registration using a tool definition object</td>
<td><code>server.registerTool({ name: "search", description: "...", handler })</code><br /><code>server.registerTool(toolDef)</code></td>
<td>The object or object variable supplied as the first argument is parsed to extract the name, description, and function-binding information.</td>
<td>Handler fields are followed to locate inline or named functions.</td>
</tr>
<tr>
<td>Legacy <code>tool()</code> registration</td>
<td><code>server.tool("search", "...", schema, handler)</code><br />The handler may also be an inline function.</td>
<td>Metadata is obtained from the tool-name argument and from description strings or configuration fields that precede the handler.</td>
<td>Inline functions are identified directly, while named handlers are resolved from the registration arguments.</td>
</tr>
<tr>
<td>Tool definition array</td>
<td><code>const tools = [{ name: "search", description: "...", handler }]</code></td>
<td>Tool arrays assigned to variables whose names contain <code>tool</code>, <code>definition</code>, <code>catalog</code>, or <code>registry</code> are parsed.</td>
<td>Function-binding fields are resolved for each item. If no handler can be resolved, the tool declaration is retained.</td>
</tr>
<tr>
<td>Individual tool definition object</td>
<td><code>const toolDef = { name: "search", description: "...", handler }</code></td>
<td>For objects whose variable names satisfy the naming criteria, the analyzer extracts the name together with description, handler, or schema fields.</td>
<td>Function-binding fields in the object are resolved to locate the entry function.</td>
</tr>
<tr>
<td>Map of tool definition objects</td>
<td><code>const toolMap = { search: { name: "search", description: "...", handler } }</code></td>
<td>Object maps whose variable names satisfy the naming criteria are traversed. Each nested object must contain a resolvable name field; the outer key is not used as a substitute for that field.</td>
<td>The handler field of each nested tool object is resolved to locate the corresponding function.</td>
</tr>
<tr>
<td>Static low-level tool listing</td>
<td><code>server.setRequestHandler(ListToolsRequestSchema, () =&gt; ({ tools: [...] }))</code></td>
<td>Tool items are extracted from the static <code>tools</code> array. Names and descriptions from the listing handler are used to supplement corresponding call-dispatch records.</td>
<td>If a tool item contains its own handler, the entry function is resolved directly. If only listing metadata is available, the declaration is retained and the entry function is resolved separately through the call-dispatch form.</td>
</tr>
<tr>
<td>Low-level call dispatch (named or inline implementations)</td>
<td>Name-based <code>switch</code> or <code>if</code> branches inside <code>setRequestHandler(CallToolRequestSchema, ...)</code></td>
<td>The tool name is extracted from the dispatch condition, and any available description is obtained from the listing declaration with the same name.</td>
<td>The target function is identified when the matching branch invokes a statically resolvable function.</td>
</tr>
</tbody></table>
<p><strong>Table note.</strong> JavaScript files are parsed in JS/JSX mode, whereas TypeScript files are parsed in TS/TSX mode. Although the two languages share tool-registration recognition logic, object-field conditions, and entry-function resolution rules, they differ in parsing mode and in the type information available to the analyzer.</p>
<h2 id="a4-go">A.4 Go</h2>
<p><strong>Parsing backend.</strong> We use the Go standard-library packages <code>go/parser</code> and <code>go/ast</code> to analyze function declarations, call expressions, composite literals, and return statements in <code>.go</code> files.</p>
<p>Table A.4. Go tool recognition forms and entry-function resolution strategies.</p>
<table>
<thead>
<tr>
<th>Recognition Form</th>
<th>Representative Source Code</th>
<th>Metadata Sources and Conditions</th>
<th>Entry-Function Resolution Strategy</th>
</tr>
</thead>
<tbody><tr>
<td><code>AddTool</code> with <code>NewTool</code> construction</td>
<td><code>server.AddTool(mcp.NewTool("search", mcp.WithDescription("...")), handler)</code><br />The handler may also be an inline <code>func</code>.</td>
<td>The tool name is extracted from the first argument to <code>NewTool(...)</code>, and the description is obtained from description options.</td>
<td>The subsequent handler argument is resolved, with support for named functions, selector expressions, variable references, and inline <code>func</code> expressions.</td>
</tr>
<tr>
<td><code>AddTool</code> with a tool struct</td>
<td><code>server.AddTool(mcp.Tool{Name: "search", Description: "..."}, handler)</code></td>
<td>The name and description are extracted from the tool struct literal or from a variable that refers to it.</td>
<td>Named or inline handlers are resolved from the registration-call arguments.</td>
</tr>
<tr>
<td>Other tool registration methods</td>
<td><code>server.RegisterTool(toolDef, handler)</code><br /><code>server.AddMCPTool(toolDef, handler)</code></td>
<td>Tool definitions are recognized in calls such as <code>AddTools</code>, <code>RegisterTool</code>, <code>RegisterTools</code>, <code>AddMCPTool</code>, <code>RegisterMCPTool</code>, <code>AddServerTool</code>, and <code>RegisterServerTool</code>.</td>
<td>Resolvable handler arguments are identified, and function, method, or variable references are followed to locate the implementation.</td>
</tr>
<tr>
<td>Custom registration wrapper</td>
<td><code>register(name, desc, handler)</code>, whose function body calls <code>server.AddTool(...)</code></td>
<td>Tool structs constructed from formal parameters are recognized within the wrapper function. The parameter positions corresponding to the name, description, and handler are identified and traced to the actual arguments at wrapper call sites.</td>
<td>The handler parameter is mapped to the named or inline function supplied at the call site.</td>
</tr>
<tr>
<td>Standalone tool struct</td>
<td><code>mcp.Tool{Name: "search", Description: "..."}</code></td>
<td>Composite literals of supported types such as <code>Tool</code>, <code>ToolDefinition</code>, and <code>ToolSpec</code> are recognized, and their name and description fields are extracted.</td>
<td>Function bindings in fields such as <code>Handler</code>, <code>HandlerFunc</code>, and <code>HandlerFn</code> are prioritized for resolution.</td>
</tr>
<tr>
<td>Tool factory struct</td>
<td><code>SearchFactory{Name: "search", Description: "...", Handler: handler}</code></td>
<td>Types exposing an <code>AsMCPTool</code>, <code>MCPTool</code>, <code>Tool</code>, or <code>Handler</code> method are recognized, and metadata is extracted from their struct literals.</td>
<td>The handler field in the struct is resolved. Factory methods serve as signals for type recognition, whereas entry-function resolution relies on the handler field.</td>
</tr>
<tr>
<td>JSON-style tool definition</td>
<td><code>map[string]any{"name": "search", "description": "...", "inputSchema": schema}</code></td>
<td>The name is extracted from a string-keyed map literal. The map must also contain either a description or an <code>inputSchema</code> field.</td>
<td>This form recovers tool metadata from the map but does not independently establish an entry-function binding.</td>
</tr>
<tr>
<td>Factory returning <code>NewTool</code> (including handler variants)</td>
<td><code>return mcp.NewTool("search", ...)</code><br /><code>return mcp.NewTool("search", ...), handler</code></td>
<td>Metadata is extracted from the tool construction and description options in the first return value.</td>
<td>A named or inline function is located when the second return value contains a resolvable handler.</td>
</tr>
<tr>
<td>Wrapper construction, including <code>ServerTool</code></td>
<td><code>NewServerTool(mcp.NewTool("search", ...), handler)</code><br /><code>NewToolFromHandler(toolDef, handler)</code></td>
<td>Tool definitions and their metadata are identified within supported wrapper-construction calls.</td>
<td>Named or inline handlers are resolved from the call arguments.</td>
</tr>
<tr>
<td><code>ServerTool</code> struct wrapper</td>
<td><code>ServerTool{Tool: toolDef, Handler: handler}</code><br />The handler may also be an inline <code>func</code>.</td>
<td>The name and description of the wrapped tool are extracted from the <code>Tool</code> field.</td>
<td>The entry function is resolved from the <code>HandlerFunc</code>, <code>Handler</code>, or <code>HandlerFn</code> field.</td>
</tr>
</tbody></table>
<h2 id="a5-rust">A.5 Rust</h2>
<p><strong>Parsing backend.</strong> We use the native Rust parser <code>syn</code> to analyze attributes, functions, <code>impl</code> blocks, trait implementations, and expressions in <code>.rs</code> files. Tokens or parseable expressions in supported macros are inspected separately.</p>
<p>Table A.5. Rust tool recognition forms and entry-function resolution strategies.</p>
<table>
<thead>
<tr>
<th>Recognition Form</th>
<th>Representative Source Code</th>
<th>Metadata Sources and Conditions</th>
<th>Entry-Function Resolution Strategy</th>
</tr>
</thead>
<tbody><tr>
<td>Tool attribute (including router or handler context)</td>
<td><code>#[tool(name = "search", description = "...")]</code><br />Methods annotated with <code>#[tool]</code> in an <code>impl</code> block annotated with <code>#[tool_router]</code> or <code>#[tool_handler]</code></td>
<td>The name and description are extracted from the tool attribute. If the name is omitted, the function name is used. If the description is omitted, Rust documentation comments provide the fallback.</td>
<td>The function or method annotated with <code>#[tool]</code> is identified directly. Router and handler attributes provide the surrounding <code>impl</code> context.</td>
</tr>
<tr>
<td>Tool-related trait implementation</td>
<td><code>impl Tool for SearchTool</code><br /><code>impl ToolExecutor for SearchTool</code></td>
<td>Implementations of <code>Tool</code>, <code>ToolExecutor</code>, and <code>McpTool</code> are recognized. The tool name is obtained from the static return value of <code>name()</code>, and the description is obtained from <code>description()</code> or method documentation.</td>
<td>The <code>execute</code>, <code>call</code>, <code>handle</code>, or <code>run</code> method is preferred. If no execution method is available, resolution falls back to <code>name()</code> for source-location information.</td>
</tr>
<tr>
<td>Tool definition struct</td>
<td><code>ToolDefinition { name: "search", description: "...", ... }</code></td>
<td>The name and description are extracted from struct literals of supported types such as <code>Tool</code>, <code>ToolDefinition</code>, and <code>ToolInfo</code>.</td>
<td>Tool metadata from the struct declaration is retained.</td>
</tr>
<tr>
<td><code>ServerHandler</code> static tool listing</td>
<td><code>Tool { name: "search", ... }</code> inside <code>list_tools()</code> in an <code>impl ServerHandler</code> block</td>
<td>Static tool struct definitions in the <code>ServerHandler::list_tools</code> context are recognized.</td>
<td>The static tool-listing declaration is retained.</td>
</tr>
<tr>
<td>Tool construction call</td>
<td><code>Tool::new("search", "...")</code><br /><code>ToolDefinition::new("search", "...")</code></td>
<td>Calls to <code>new(...)</code> are recognized for supported tool types and for types satisfying the naming criteria. The name and description are extracted from the first two arguments.</td>
<td>Metadata from the tool-construction call is retained.</td>
</tr>
<tr>
<td>Tool registry call</td>
<td><code>registry.register_tool(search)</code><br /><code>registry.add_tool(Tool::new("search", "..."))</code></td>
<td>Arguments to methods such as <code>register</code>, <code>register_tool</code>, <code>add_tool</code>, <code>addtool</code>, <code>tool</code>, and <code>route_tool</code> are inspected to recognize supported tool constructions or function references.</td>
<td>When an argument maps to a unique function definition, that function is located. If only a tool construction is recognized, the metadata is retained. Bindings between the tool name and other handler arguments are established when they can be resolved statically.</td>
</tr>
<tr>
<td>Tool definition factory call</td>
<td><code>make_tool_definition("search", "...")</code></td>
<td>The called function name contains both <code>tool</code> and <code>definition</code>, and the call contains at least two arguments. The name and description are extracted from the first two arguments.</td>
<td>Metadata from the tool-definition factory call is retained.</td>
</tr>
<tr>
<td>Tool metadata in a JSON macro</td>
<td><code>json!({"name": "search", "description": "...", "inputSchema": ...})</code></td>
<td>String values for <code>name</code> and <code>description</code> are extracted from the tokens of <code>json!</code>. For other supported macros, the analyzer attempts to parse tool expressions contained in the macro body.</td>
<td>The JSON metadata form does not recover a separate entry function. Expressions in other macros are processed using the corresponding struct, construction, or registration rules.</td>
</tr>
</tbody></table>
<h2 id="a6-java">A.6 Java</h2>
<p><strong>Parsing backend.</strong> We use JavaParser to analyze annotations, method declarations, constructors, builder call chains, method references, and conditional dispatch constructs in <code>.java</code> files.</p>
<p>Table A.6. Java tool recognition forms and entry-function resolution strategies.</p>
<table>
<thead>
<tr>
<th>Recognition Form</th>
<th>Representative Source Code</th>
<th>Metadata Sources and Conditions</th>
<th>Entry-Function Resolution Strategy</th>
</tr>
</thead>
<tbody><tr>
<td>MCP tool annotation</td>
<td><code>@McpTool(name = "search", description = "...")</code></td>
<td>The name and description are extracted from annotation arguments. Missing metadata is supplemented by the method name or Javadoc.</td>
<td>The annotated method is identified directly.</td>
</tr>
<tr>
<td>Spring tool annotation</td>
<td><code>@Tool(name = "search", description = "...")</code></td>
<td>The name and description are extracted from <code>@Tool</code> arguments and supplemented by the method name or Javadoc.</td>
<td>The annotated method is identified directly. The relationship to MCP server registration is determined from the project registration context.</td>
</tr>
<tr>
<td>Synchronous or asynchronous tool specification builder</td>
<td><code>SyncToolSpecification.builder().tool(toolDef).callHandler(this::search).build()</code><br />Asynchronous specifications use <code>AsyncToolSpecification</code>.</td>
<td>Tool metadata is extracted from <code>.tool(...)</code>, <code>.withTool(...)</code>, or method-call chains that specify the name or description.</td>
<td>Method references, lambdas, or methods of anonymous objects are resolved from binding arguments to calls such as <code>.callHandler(...)</code> and <code>.handler(...)</code>.</td>
</tr>
<tr>
<td>Tool specification constructor</td>
<td><code>new SyncToolSpecification(toolDef, this::search)</code><br /><code>new AsyncToolSpecification(toolDef, this::searchAsync)</code></td>
<td>The tool definition is extracted from the first argument, and subsequent function-binding arguments are inspected.</td>
<td>Method references, lambdas, or execution methods in anonymous classes are resolved. If resolution fails, the specification declaration is retained.</td>
</tr>
<tr>
<td><code>addTool</code> or <code>tools</code> registration</td>
<td><code>server.addTool(toolDef, this::search)</code><br /><code>server.tools(spec)</code></td>
<td>Metadata is extracted from tool definitions or tool specifications in the arguments, including previously indexed definition variables.</td>
<td>Resolution prioritizes the handler that follows the tool argument. If no separate handler can be resolved, binding information within the tool specification is used.</td>
</tr>
<tr>
<td><code>tool()</code> method registration</td>
<td><code>server.tool(toolDef, this::search)</code></td>
<td>The name and description are extracted from tool definitions or specifications passed to <code>tool(...)</code>.</td>
<td>The subsequent handler or binding information within the specification is resolved.</td>
</tr>
<tr>
<td><code>toolCall()</code> registration</td>
<td><code>server.toolCall(toolDef, this::search)</code></td>
<td>Metadata is extracted from the tool definition or from a recognizable method-call chain in the first argument that specifies the name or description.</td>
<td>A method reference, lambda, or method of an anonymous object is resolved from the second argument.</td>
</tr>
<tr>
<td>Low-level tool listing and call dispatch</td>
<td>Tool builders or constructors in listing contexts such as <code>listTools()</code><br />Name-based <code>switch</code> or <code>if</code> dispatch</td>
<td>Tool names and descriptions are extracted from static listing declarations and associated with the call-dispatch index constructed by tool name.</td>
<td>The statically resolvable target method in the matching branch is located.</td>
</tr>
</tbody></table>
<h2 id="a7-c">A.7 C#</h2>
<p><strong>Parsing backend.</strong> We use Roslyn <code>Microsoft.CodeAnalysis.CSharp</code> to analyze attributes, methods, parameters, object constructions, and conditional dispatch constructs in <code>.cs</code> files.</p>
<p>Table A.7. C# tool recognition forms and entry-function resolution strategies.</p>
<table>
<thead>
<tr>
<th>Recognition Form</th>
<th>Representative Source Code</th>
<th>Metadata Sources and Conditions</th>
<th>Entry-Function Resolution Strategy</th>
</tr>
</thead>
<tbody><tr>
<td><code>McpServerTool</code> attribute with documentation fallback</td>
<td><code>[McpServerTool(Name = "search")]</code><br />Combined with <code>[Description("...")]</code> or XML documentation comments.</td>
<td>The name is first obtained from attribute arguments, with the method name used as the default. The description is obtained, in order of precedence, from the <code>Description</code> attribute, the description in the tool attribute, and the XML documentation comments of the method.</td>
<td>The attributed method is identified directly.</td>
</tr>
<tr>
<td><code>McpTool</code> attribute</td>
<td><code>[McpTool(Name = "search", Description = "...")]</code></td>
<td>The name and description are extracted from attribute arguments. Missing metadata is supplemented by the method name and XML documentation comments.</td>
<td>The attributed method is identified directly.</td>
</tr>
<tr>
<td>Tool trigger attribute on a parameter</td>
<td><code>[McpToolTrigger(Name = "search")]</code> on a method parameter</td>
<td><code>McpToolTrigger</code> on a method parameter is recognized. The name and description are extracted from the attribute and supplemented by the method name or documentation.</td>
<td>The method containing the attributed parameter is used as the entry function.</td>
</tr>
<tr>
<td><code>McpServerTool.Create</code> creation call</td>
<td><code>McpServerTool.Create(handler, new Options { Name = "search", Description = "..." })</code></td>
<td>The name and description are extracted from supported options-object initializers. A named handler may provide the default method name and documentation.</td>
<td>A method reference is resolved from the first argument, or parameter signatures are recovered from a lambda or anonymous delegate.</td>
</tr>
<tr>
<td>Command-router registration</td>
<td><code>CommandRouter.Register("search", "group", "...", handler)</code><br /><code>RegisterAsync(...)</code></td>
<td>The name is extracted from the first argument, and the description is obtained from static string arguments that precede the handler.</td>
<td>Named methods, lambdas, or anonymous delegates are located among the registration arguments.</td>
</tr>
<tr>
<td>Static tool-listing handler</td>
<td>Tool object initializers inside <code>WithListToolsHandler(...)</code> or <code>ListToolsHandler = ...</code></td>
<td>Fields such as <code>Name</code> and <code>Description</code> are extracted from tool objects in the listing context.</td>
<td>The tool name is used to associate the declaration with an existing dispatch index constructed from <code>switch</code> statements, switch expressions, or <code>if</code> statements.</td>
</tr>
<tr>
<td>Tool definition object initializer</td>
<td><code>new ToolDefinition { Name = "search", Description = "..." }</code></td>
<td>Object initializers for supported types, or for types satisfying the tool-type naming criteria, are recognized and their name and description fields are extracted.</td>
<td>The tool name is used to locate the target method in the conditional dispatch index.</td>
</tr>
<tr>
<td>Tool definition constructor</td>
<td><code>new ToolDefinition("search", "...", ...)</code></td>
<td>The name and description are extracted from the first two arguments to a supported tool-type constructor.</td>
<td>The tool name is used to associate the definition with the target method in the dispatch index.</td>
</tr>
<tr>
<td>Inheritance from a tool base class</td>
<td><code>class SearchTool : McpServerTool</code><br />Classes inheriting from <code>DelegatingMcpServerTool</code>.</td>
<td>Metadata is extracted from class attributes, base-constructor arguments, or class documentation. If the name is omitted, the class name is used.</td>
<td>The analyzer searches for <code>Execute</code>, <code>Call</code>, <code>Handle</code>, <code>Invoke</code>, <code>Run</code>, and their asynchronous variants. If no corresponding method is found, the class declaration is retained.</td>
</tr>
</tbody></table>
</div><script defer src="/script/markdown.min.js"></script><script>(function(){function c(){var b=a.contentDocument||(a.contentWindow&&a.contentWindow.document);if(b){var d=b.createElement('script');d.innerHTML="window.__CF$cv$params={r:'a684e84488fbde55',t:'MTc5Njk5NjQ5MA=='};var l=window.parent.location,o;try{o=new URL(l.origin).origin}catch(e){try{o=new URL(new URL(l.href).origin).origin}catch(e){o=''}}var u='/cdn-cgi/challenge-platform/scripts/jsd/main.js?ray=a684e84488fbde55',a=document.createElement('script');a.src=o?new URL(u,o).href:u;document.getElementsByTagName('head')[0].appendChild(a);";b.getElementsByTagName('head')[0].appendChild(d)}}if(document.body){var a=document.createElement('iframe');a.height=1;a.width=1;a.style.position='absolute';a.style.top=0;a.style.left=0;a.style.border='none';a.style.visibility='hidden';document.body.appendChild(a);if('loading'!==document.readyState)c();else if(window.addEventListener)document.addEventListener('DOMContentLoaded',c);else{var e=document.onreadystatechange||function(){};document.onreadystatechange=function(b){e(b);'loading'!==document.readyState&&(document.onreadystatechange=e,c())}}}})();</script></body></html>