/*
[redacted non-English text]:
  [redacted non-English text] C# MCP Server [redacted non-English text]，[redacted non-English text] Roslyn(Microsoft.CodeAnalysis.CSharp)
  [redacted non-English text] .cs [redacted non-English text] AST [redacted non-English text]，[redacted non-English text] MCP Tool，[redacted non-English text] Tool Entry Function，
  [redacted non-English text]:
    server_name / tool_name / description / signature / return

[redacted non-English text]:
  1. [redacted non-English text] .NET SDK 8.0 [redacted non-English text]，[redacted non-English text] dotnet [redacted non-English text]。
  2. [redacted non-English text] dotnet restore [redacted non-English text] dotnet build -c Release。
     [redacted non-English text] Microsoft.CodeAnalysis.CSharp。
  3. [redacted non-English text] MCP Server [redacted non-English text]；[redacted non-English text] parser [redacted non-English text]、
     [redacted non-English text] restore [redacted non-English text]、[redacted non-English text]。

[redacted non-English text]:
  [redacted non-English text] parser [redacted non-English text]:
    dotnet run --project G:\csharp_mcp_tool_parser -- --check-deps

  [redacted non-English text] C# MCP Server [redacted non-English text]:
    dotnet run --project G:\csharp_mcp_tool_parser -- --project-dir G:\servers\demo

  [redacted non-English text] C# [redacted non-English text]:
    dotnet run --project G:\csharp_mcp_tool_parser -- --project-dir G:\servers\demo --max-csharp-files-per-project 300

  [redacted non-English text]:
    dotnet run --project G:\csharp_mcp_tool_parser -- --project-dir G:\servers\demo --include-tests

[redacted non-English text]:
  --check-deps
      [redacted non-English text] Roslyn parser [redacted non-English text]，[redacted non-English text]。
  --project-dir PATH
      [redacted non-English text] MCP Server [redacted non-English text]。[redacted non-English text] --check-deps [redacted non-English text]。
  --max-file-size-mb N
      [redacted non-English text] N MB [redacted non-English text] .cs [redacted non-English text]。[redacted non-English text] 2。
  --max-csharp-files-per-project N
      [redacted non-English text] N [redacted non-English text] .cs [redacted non-English text]。[redacted non-English text] 300；[redacted non-English text] 0 [redacted non-English text]。
  --include-tests
      [redacted non-English text] *Test.cs、*Tests.cs、tests/test/TestResults [redacted non-English text]；[redacted non-English text]。

[redacted non-English text]:
  [redacted non-English text] stdout [redacted non-English text] JSON [redacted non-English text]，[redacted non-English text] tools.csharp、stats.csharp、failures、pattern_names [redacted non-English text]。
  [redacted non-English text] csharp_mcp_tool_extractor.py [redacted non-English text]；[redacted non-English text]。
*/

using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;
using static Helpers;

internal static class Program
{
public static int Main(string[] args)
{

string[] patternNames =
{
    "csharp_mcp_server_tool_attribute",
    "csharp_mcp_server_tool_attribute_doc",
    "csharp_mcp_tool_attribute",
    "csharp_mcp_tool_trigger_attribute",
    "csharp_mcp_tool_create",
    "csharp_command_router_registration",
    "csharp_mcp_handlers_list_tools",
    "csharp_tool_definition_object",
    "csharp_tool_definition_constructor",
    "csharp_mcp_tool_inheritance"
};

HashSet<string> skipDirs = new(StringComparer.OrdinalIgnoreCase)
{
    "$recycle.bin",
    ".git",
    ".hg",
    ".svn",
    ".vs",
    ".vscode",
    ".idea",
    ".nuget",
    "bin",
    "obj",
    "build",
    "coverage",
    "dist",
    "node_modules",
    "packages",
    "TestResults",
    "tmp",
    "vendor",
    "vendors"
};

HashSet<string> toolStructNames = new(StringComparer.Ordinal)
{
    "Tool",
    "ToolDefinition",
    "ToolInfo",
    "ToolSpec",
    "ToolMetadata",
    "McpTool",
    "McpToolDefinition",
    "McpServerTool"
};

HashSet<string> toolBaseNames = new(StringComparer.Ordinal)
{
    "McpServerTool",
    "DelegatingMcpServerTool"
};

string[] nameKeys = { "Name", "ToolName", "Id", "name", "toolName", "tool_name", "id" };
string[] descriptionKeys =
{
    "Description",
    "ToolDescription",
    "Summary",
    "HelpText",
    "FullDescription",
    "ShortDescription",
    "description",
    "toolDescription",
    "summary",
    "helpText"
};

string[] executeMethodNames =
{
    "Execute",
    "ExecuteAsync",
    "Call",
    "CallAsync",
    "Handle",
    "HandleAsync",
    "Invoke",
    "InvokeAsync",
    "Run",
    "RunAsync"
};

HashSet<string> ignoredInvocationNames = new(StringComparer.Ordinal)
{
    "Ok",
    "Error",
    "Success",
    "FromResult",
    "FromException",
    "Create",
    "Add",
    "AddRange",
    "WithArguments",
    "ToString",
    "GetValueOrDefault",
    "GetString",
    "GetProperty",
    "Serialize",
    "Deserialize"
};

Options options = Options.Parse(args);
if (options.CheckDeps)
{
    WriteJson(new Dictionary<string, object?>
    {
        ["ok"] = true,
        ["parser"] = "roslyn_csharp",
        ["parser_backend"] = ParserBackend,
        ["schema_version"] = SchemaVersion,
        ["language"] = Language,
        ["runtime"] = Environment.Version.ToString()
    });
    return 0;
}

try
{
    options.Validate();
    var analyzer = new ProjectAnalyzer(
        options,
        patternNames,
        skipDirs,
        toolStructNames,
        toolBaseNames,
        nameKeys,
        descriptionKeys,
        executeMethodNames,
        ignoredInvocationNames);
    WriteJson(analyzer.Analyze());
    return 0;
}
catch (Exception ex)
{
    Console.Error.WriteLine(ex.ToString());
    return 1;
}

}
}

internal static class Helpers
{
public const string Language = "csharp";
public const string ParserBackend = "roslyn_csharp_mcp_v2";
public const int SchemaVersion = 2;

public static void WriteJson(object value)
{
    var jsonOptions = new JsonSerializerOptions
    {
        Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
        WriteIndented = false
    };
    Console.OutputEncoding = Encoding.UTF8;
    Console.WriteLine(JsonSerializer.Serialize(value, jsonOptions));
}

public static string NormalizeWhitespaceText(string text)
{
    var builder = new StringBuilder();
    var inWhitespace = false;
    foreach (var ch in text)
    {
        if (char.IsWhiteSpace(ch))
        {
            if (!inWhitespace && builder.Length > 0)
            {
                builder.Append(' ');
            }
            inWhitespace = true;
            continue;
        }
        builder.Append(ch);
        inWhitespace = false;
    }
    return builder.ToString().Trim();
}

public static string SlashPath(string path) => Path.GetFullPath(path).Replace('\\', '/');

public static string RelativePath(string root, string path)
{
    try
    {
        return Path.GetRelativePath(root, path).Replace('\\', '/');
    }
    catch
    {
        return SlashPath(path);
    }
}

public static int LineOf(SyntaxNode node)
{
    return node.SyntaxTree.GetLineSpan(node.Span).StartLinePosition.Line + 1;
}

public static int EndLineOf(SyntaxNode node)
{
    return node.SyntaxTree.GetLineSpan(node.Span).EndLinePosition.Line + 1;
}

public static string LastSegment(string text)
{
    var value = text.Trim();
    if (value.Length == 0)
    {
        return "";
    }
    foreach (var separator in new[] { "::", ".", "+" })
    {
        var index = value.LastIndexOf(separator, StringComparison.Ordinal);
        if (index >= 0)
        {
            value = value[(index + separator.Length)..];
        }
    }
    var stopChars = new[] { '<', '(', '{', '[', ' ', '\n', '\r', '\t', '?' };
    var stop = value.IndexOfAny(stopChars);
    if (stop >= 0)
    {
        value = value[..stop];
    }
    return value.Trim('&', '*', ' ', '?');
}

public static string AttributeShortName(AttributeSyntax attribute)
{
    var value = LastSegment(attribute.Name.ToString());
    const string suffix = "Attribute";
    if (value.EndsWith(suffix, StringComparison.Ordinal) && value.Length > suffix.Length)
    {
        value = value[..^suffix.Length];
    }
    return value;
}

public static bool IsAttribute(AttributeSyntax attribute, string name)
{
    return string.Equals(AttributeShortName(attribute), name, StringComparison.Ordinal);
}

public static IEnumerable<AttributeArgumentSyntax> AttributeArguments(AttributeSyntax attribute)
{
    if (attribute.ArgumentList is null)
    {
        yield break;
    }
    foreach (var argument in attribute.ArgumentList.Arguments)
    {
        yield return argument;
    }
}

public static IEnumerable<AttributeSyntax> AllAttributes(MemberDeclarationSyntax member)
{
    return member.AttributeLists.SelectMany(list => list.Attributes);
}

public static IEnumerable<AttributeSyntax> AllAttributes(ParameterSyntax parameter)
{
    return parameter.AttributeLists.SelectMany(list => list.Attributes);
}

public static string? AttributeNamedString(AttributeSyntax attribute, IEnumerable<string> keys, Func<ExpressionSyntax?, string?> staticString)
{
    foreach (var key in keys)
    {
        foreach (var arg in AttributeArguments(attribute))
        {
            var actualName = arg.NameEquals?.Name.Identifier.ValueText ?? arg.NameColon?.Name.Identifier.ValueText;
            if (string.Equals(actualName, key, StringComparison.Ordinal) ||
                string.Equals(actualName, key, StringComparison.OrdinalIgnoreCase))
            {
                var value = staticString(arg.Expression);
                if (!string.IsNullOrWhiteSpace(value))
                {
                    return value;
                }
            }
        }
    }
    return null;
}

public static string? AttributeFirstPositionalString(AttributeSyntax attribute, Func<ExpressionSyntax?, string?> staticString)
{
    return AttributePositionalString(attribute, 0, staticString);
}

public static string? AttributePositionalString(AttributeSyntax attribute, int index, Func<ExpressionSyntax?, string?> staticString)
{
    var positionalIndex = 0;
    foreach (var arg in AttributeArguments(attribute))
    {
        if (arg.NameEquals is not null || arg.NameColon is not null)
        {
            continue;
        }
        if (positionalIndex == index)
        {
            var value = staticString(arg.Expression);
            if (!string.IsNullOrWhiteSpace(value))
            {
                return value;
            }
            return null;
        }
        positionalIndex++;
    }
    return null;
}

public static string? XmlDocSummary(MemberDeclarationSyntax member)
{
    var summaries = new List<string>();
    foreach (var trivia in member.GetLeadingTrivia())
    {
        if (!trivia.HasStructure)
        {
            continue;
        }
        var structure = trivia.GetStructure();
        if (structure is null)
        {
            continue;
        }
        foreach (var element in structure.DescendantNodes().OfType<XmlElementSyntax>())
        {
            var name = element.StartTag?.Name?.LocalName.ValueText;
            if (!string.Equals(name, "summary", StringComparison.OrdinalIgnoreCase))
            {
                continue;
            }
            var text = NormalizeWhitespaceText(string.Concat(element.Content.Select(part => part.ToString())));
            if (!string.IsNullOrWhiteSpace(text))
            {
                summaries.Add(text);
            }
        }
    }
    return summaries.Count == 0 ? null : string.Join("\n", summaries);
}

public static string MethodSignature(MethodDeclarationSyntax method)
{
    var parts = new List<string>();
    var modifiers = method.Modifiers.ToString();
    if (!string.IsNullOrWhiteSpace(modifiers))
    {
        parts.Add(modifiers);
    }
    parts.Add(method.ReturnType.ToString());
    var explicitInterface = method.ExplicitInterfaceSpecifier is null ? "" : method.ExplicitInterfaceSpecifier + ".";
    parts.Add(explicitInterface + method.Identifier.ValueText + method.TypeParameterList + method.ParameterList);
    if (method.ConstraintClauses.Count > 0)
    {
        parts.Add(string.Join(" ", method.ConstraintClauses.Select(clause => clause.ToString())));
    }
    return NormalizeWhitespaceText(string.Join(" ", parts));
}

public static string ConstructorSignature(ConstructorDeclarationSyntax constructor)
{
    var parts = new List<string>();
    var modifiers = constructor.Modifiers.ToString();
    if (!string.IsNullOrWhiteSpace(modifiers))
    {
        parts.Add(modifiers);
    }
    parts.Add(constructor.Identifier.ValueText + constructor.ParameterList);
    return NormalizeWhitespaceText(string.Join(" ", parts));
}

public static string ContainingTypeName(SyntaxNode node)
{
    var types = node.Ancestors().OfType<TypeDeclarationSyntax>().Reverse().Select(type => type.Identifier.ValueText);
    return string.Join(".", types);
}

public static string InvocationName(InvocationExpressionSyntax invocation)
{
    return invocation.Expression switch
    {
        IdentifierNameSyntax identifier => identifier.Identifier.ValueText,
        GenericNameSyntax generic => generic.Identifier.ValueText,
        MemberAccessExpressionSyntax member => member.Name switch
        {
            IdentifierNameSyntax identifier => identifier.Identifier.ValueText,
            GenericNameSyntax generic => generic.Identifier.ValueText,
            _ => member.Name.ToString()
        },
        MemberBindingExpressionSyntax binding => binding.Name switch
        {
            IdentifierNameSyntax identifier => identifier.Identifier.ValueText,
            GenericNameSyntax generic => generic.Identifier.ValueText,
            _ => binding.Name.ToString()
        },
        _ => LastSegment(invocation.Expression.ToString())
    };
}

public static string InvocationOwnerName(InvocationExpressionSyntax invocation)
{
    if (invocation.Expression is MemberAccessExpressionSyntax member)
    {
        return LastSegment(member.Expression.ToString());
    }
    return "";
}

public static IEnumerable<string> InvocationGenericTypeNames(InvocationExpressionSyntax invocation)
{
    NameSyntax? name = invocation.Expression switch
    {
        GenericNameSyntax generic => generic,
        MemberAccessExpressionSyntax { Name: GenericNameSyntax generic } => generic,
        _ => null
    };
    if (name is not GenericNameSyntax genericName)
    {
        yield break;
    }
    foreach (var typeArg in genericName.TypeArgumentList.Arguments)
    {
        var value = LastSegment(typeArg.ToString());
        if (!string.IsNullOrWhiteSpace(value))
        {
            yield return value;
        }
    }
}

public static string? AssignmentLeftName(ExpressionSyntax left)
{
    return left switch
    {
        IdentifierNameSyntax identifier => identifier.Identifier.ValueText,
        MemberAccessExpressionSyntax member => member.Name.Identifier.ValueText,
        ImplicitElementAccessSyntax implicitElement => implicitElement.ArgumentList.ToString(),
        _ => LastSegment(left.ToString())
    };
}

public static bool IsNameKey(string key, IEnumerable<string> keys)
{
    return keys.Any(candidate =>
        string.Equals(candidate, key, StringComparison.Ordinal) ||
        string.Equals(candidate, key, StringComparison.OrdinalIgnoreCase));
}

public static IEnumerable<AssignmentExpressionSyntax> InitializerAssignments(ObjectCreationExpressionSyntax creation)
{
    if (creation.Initializer is null)
    {
        yield break;
    }
    foreach (var expression in creation.Initializer.Expressions)
    {
        if (expression is AssignmentExpressionSyntax assignment)
        {
            yield return assignment;
        }
    }
}

public static IEnumerable<AssignmentExpressionSyntax> InitializerAssignments(ImplicitObjectCreationExpressionSyntax creation)
{
    if (creation.Initializer is null)
    {
        yield break;
    }
    foreach (var expression in creation.Initializer.Expressions)
    {
        if (expression is AssignmentExpressionSyntax assignment)
        {
            yield return assignment;
        }
    }
}

public static string? FirstAssignmentString(
    IEnumerable<AssignmentExpressionSyntax> assignments,
    IEnumerable<string> keys,
    Func<ExpressionSyntax?, string?> staticString)
{
    foreach (var key in keys)
    {
        foreach (var assignment in assignments)
        {
            var name = AssignmentLeftName(assignment.Left);
            if (name is not null && IsNameKey(name, new[] { key }))
            {
                var value = staticString(assignment.Right);
                if (!string.IsNullOrWhiteSpace(value))
                {
                    return value;
                }
            }
        }
    }
    return null;
}

public static bool IsToolTypeName(string typeName, ISet<string> toolNames)
{
    var simple = LastSegment(typeName);
    return toolNames.Contains(simple) ||
           simple.EndsWith("Tool", StringComparison.Ordinal) ||
           simple.EndsWith("ToolDefinition", StringComparison.Ordinal) ||
           simple.EndsWith("ToolInfo", StringComparison.Ordinal) ||
           simple.EndsWith("ToolSpec", StringComparison.Ordinal);
}

public static bool IsMcpServerToolCreate(InvocationExpressionSyntax invocation)
{
    if (!string.Equals(InvocationName(invocation), "Create", StringComparison.Ordinal))
    {
        return false;
    }
    var owner = InvocationOwnerName(invocation);
    return string.Equals(owner, "McpServerTool", StringComparison.Ordinal) ||
           owner.EndsWith("McpServerTool", StringComparison.Ordinal);
}

public static bool IsCommandRouterRegisterInvocation(InvocationExpressionSyntax invocation)
{
    var name = InvocationName(invocation);
    if (!string.Equals(name, "Register", StringComparison.Ordinal) &&
        !string.Equals(name, "RegisterAsync", StringComparison.Ordinal))
    {
        return false;
    }
    var owner = InvocationOwnerName(invocation);
    return string.Equals(owner, "CommandRouter", StringComparison.Ordinal) ||
           owner.EndsWith("CommandRouter", StringComparison.Ordinal);
}

public static bool IsInsideListToolsHandler(SyntaxNode node)
{
    foreach (var ancestor in node.Ancestors())
    {
        if (ancestor is InvocationExpressionSyntax invocation &&
            string.Equals(InvocationName(invocation), "WithListToolsHandler", StringComparison.Ordinal))
        {
            return true;
        }
        if (ancestor is AssignmentExpressionSyntax assignment)
        {
            var name = AssignmentLeftName(assignment.Left);
            if (string.Equals(name, "ListToolsHandler", StringComparison.Ordinal))
            {
                return true;
            }
        }
    }
    return false;
}

}

sealed class Options
{
    public bool CheckDeps { get; private set; }
    public string? ProjectDir { get; private set; }
    public double MaxFileSizeMb { get; private set; } = 2.0;
    public int MaxCSharpFilesPerProject { get; private set; } = 300;
    public bool IncludeTests { get; private set; }

    public static Options Parse(string[] args)
    {
        var options = new Options();
        for (var index = 0; index < args.Length; index++)
        {
            var arg = args[index];
            switch (arg)
            {
                case "--check-deps":
                    options.CheckDeps = true;
                    break;
                case "--project-dir":
                    options.ProjectDir = RequireValue(args, ref index, arg);
                    break;
                case "--max-file-size-mb":
                    options.MaxFileSizeMb = double.Parse(RequireValue(args, ref index, arg));
                    break;
                case "--max-csharp-files-per-project":
                    options.MaxCSharpFilesPerProject = int.Parse(RequireValue(args, ref index, arg));
                    break;
                case "--include-tests":
                    options.IncludeTests = true;
                    break;
                default:
                    throw new ArgumentException($"unknown argument: {arg}");
            }
        }
        return options;
    }

    public void Validate()
    {
        if (string.IsNullOrWhiteSpace(ProjectDir))
        {
            throw new ArgumentException("--project-dir is required unless --check-deps is used");
        }
        if (!Directory.Exists(ProjectDir))
        {
            throw new DirectoryNotFoundException(ProjectDir);
        }
        if (MaxFileSizeMb <= 0)
        {
            throw new ArgumentException("--max-file-size-mb must be greater than 0");
        }
        if (MaxCSharpFilesPerProject < 0)
        {
            throw new ArgumentException("--max-csharp-files-per-project must be greater than or equal to 0");
        }
    }

    private static string RequireValue(string[] args, ref int index, string name)
    {
        if (index + 1 >= args.Length)
        {
            throw new ArgumentException($"{name} requires a value");
        }
        index++;
        return args[index];
    }
}

sealed class SourceFile
{
    public required string Path { get; init; }
    public required string RelativePath { get; init; }
    public required CompilationUnitSyntax Root { get; init; }
}

sealed class Failure
{
    public required string ServerName { get; init; }
    public required string Language { get; init; }
    public string? FilePath { get; init; }
    public required string Stage { get; init; }
    public required string ErrorType { get; init; }
    public required string Error { get; init; }

    public Dictionary<string, object?> ToDictionary() => new()
    {
        ["server_name"] = ServerName,
        ["language"] = Language,
        ["file_path"] = FilePath,
        ["stage"] = Stage,
        ["error_type"] = ErrorType,
        ["error"] = Error
    };
}

sealed class Stats
{
    public int ParsedFiles { get; set; }
    public int CSharpFilesSeen { get; set; }
    public int SkippedLargeFiles { get; set; }
    public int SkippedFileLimitFiles { get; set; }
    public int ParseFailureCount { get; set; }
    public bool FileLimitReached { get; set; }

    public Dictionary<string, object?> ToDictionary() => new()
    {
        ["parsed_files"] = ParsedFiles,
        ["csharp_files_seen"] = CSharpFilesSeen,
        ["skipped_large_files"] = SkippedLargeFiles,
        ["skipped_file_limit_files"] = SkippedFileLimitFiles,
        ["parse_failure_count"] = ParseFailureCount,
        ["file_limit_reached"] = FileLimitReached
    };
}

sealed class MethodInfo
{
    public required string Name { get; init; }
    public required string QualifiedName { get; init; }
    public required string Signature { get; init; }
    public required string ReturnText { get; init; }
    public required string FilePath { get; init; }
    public required string ContainingType { get; init; }
    public string? Doc { get; init; }
    public required MethodDeclarationSyntax Node { get; init; }
}

sealed class ToolRecord
{
    public required string ServerName { get; init; }
    public required string ToolName { get; init; }
    public string? Description { get; init; }
    public string? Signature { get; init; }
    public string? ReturnText { get; init; }
    public required string Language { get; init; }
    public required string FilePath { get; init; }
    public required int Line { get; init; }
    public required int EndLine { get; init; }
    public required string Pattern { get; init; }
    public required string Confidence { get; init; }

    public Dictionary<string, object?> ToDictionary() => new()
    {
        ["server_name"] = ServerName,
        ["tool_name"] = ToolName,
        ["description"] = Description,
        ["signature"] = Signature,
        ["return"] = ReturnText,
        ["language"] = Language,
        ["file_path"] = FilePath,
        ["line"] = Line,
        ["end_line"] = EndLine,
        ["pattern"] = Pattern,
        ["confidence"] = Confidence
    };
}

sealed class ProjectAnalyzer
{
    private readonly Options _options;
    private readonly string[] _patternNames;
    private readonly HashSet<string> _skipDirs;
    private readonly HashSet<string> _toolStructNames;
    private readonly HashSet<string> _toolBaseNames;
    private readonly string[] _nameKeys;
    private readonly string[] _descriptionKeys;
    private readonly string[] _executeMethodNames;
    private readonly HashSet<string> _ignoredInvocationNames;
    private readonly string _root;
    private readonly string _serverName;
    private readonly List<SourceFile> _files = new();
    private readonly List<Failure> _failures = new();
    private readonly Stats _stats = new();
    private readonly List<MethodInfo> _methods = new();
    private readonly Dictionary<string, List<MethodInfo>> _methodsByName = new(StringComparer.Ordinal);
    private readonly Dictionary<SyntaxTree, string> _relativePathByTree = new();
    private readonly Dictionary<string, List<string>> _stringConstants = new(StringComparer.Ordinal);
    private readonly HashSet<string> _registeredToolTypes = new(StringComparer.Ordinal);
    private readonly Dictionary<string, MethodInfo> _matchHandlersByTool = new(StringComparer.Ordinal);
    private bool _hasWithToolsFromAssembly;

    public ProjectAnalyzer(
        Options options,
        string[] patternNames,
        HashSet<string> skipDirs,
        HashSet<string> toolStructNames,
        HashSet<string> toolBaseNames,
        string[] nameKeys,
        string[] descriptionKeys,
        string[] executeMethodNames,
        HashSet<string> ignoredInvocationNames)
    {
        _options = options;
        _patternNames = patternNames;
        _skipDirs = skipDirs;
        _toolStructNames = toolStructNames;
        _toolBaseNames = toolBaseNames;
        _nameKeys = nameKeys;
        _descriptionKeys = descriptionKeys;
        _executeMethodNames = executeMethodNames;
        _ignoredInvocationNames = ignoredInvocationNames;
        _root = Path.GetFullPath(options.ProjectDir!);
        _serverName = new DirectoryInfo(_root).Name;
    }

    public Dictionary<string, object?> Analyze()
    {
        LoadFiles();
        IndexMethodsAndConstants();
        IndexBuilderSignals();
        IndexMatchHandlers();

        var tools = new List<ToolRecord>();
        tools.AddRange(ExtractAttributeTools());
        tools.AddRange(ExtractMcpToolTriggerTools());
        tools.AddRange(ExtractMcpServerToolCreateTools());
        tools.AddRange(ExtractCommandRouterRegistrationTools());
        tools.AddRange(ExtractObjectTools());
        tools.AddRange(ExtractConstructorTools());
        tools.AddRange(ExtractInheritanceTools());

        var rawCount = tools.Count;
        var rawPatternCounts = PatternCounts(tools);
        var dedupedTools = DeduplicateTools(tools);

        return new Dictionary<string, object?>
        {
            ["schema_version"] = SchemaVersion,
            ["parser_backend"] = ParserBackend,
            ["server_name"] = _serverName,
            ["project_path"] = SlashPath(_root),
            ["language"] = Language,
            ["tools"] = new Dictionary<string, object?>
            {
                [Language] = dedupedTools.Select(tool => tool.ToDictionary()).ToList()
            },
            ["raw_tool_counts"] = new Dictionary<string, object?> { [Language] = rawCount },
            ["pattern_counts_raw"] = new Dictionary<string, object?> { [Language] = rawPatternCounts },
            ["stats"] = new Dictionary<string, object?> { [Language] = _stats.ToDictionary() },
            ["failures"] = _failures.Select(failure => failure.ToDictionary()).ToList(),
            ["pattern_names"] = _patternNames
        };
    }

    private void LoadFiles()
    {
        var maxBytes = (long)(_options.MaxFileSizeMb * 1024 * 1024);
        var stack = new Stack<string>();
        stack.Push(_root);
        var parseOptions = new CSharpParseOptions(LanguageVersion.Preview, DocumentationMode.Parse);

        while (stack.Count > 0)
        {
            var current = stack.Pop();
            string[] directories;
            string[] files;
            try
            {
                directories = Directory.GetDirectories(current);
                files = Directory.GetFiles(current, "*.cs");
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                AddFailure(RelativePath(_root, current), "walk", ex);
                continue;
            }

            foreach (var directory in directories.OrderBy(path => DirectoryPriority(Path.GetFileName(path))).ThenBy(path => path, StringComparer.OrdinalIgnoreCase).Reverse())
            {
                if (!ShouldSkipDir(directory))
                {
                    stack.Push(directory);
                }
            }

            foreach (var path in files.OrderBy(path => path, StringComparer.OrdinalIgnoreCase))
            {
                if (ShouldSkipFile(path))
                {
                    continue;
                }
                _stats.CSharpFilesSeen++;
                if (_options.MaxCSharpFilesPerProject > 0 && _stats.ParsedFiles >= _options.MaxCSharpFilesPerProject)
                {
                    _stats.SkippedFileLimitFiles++;
                    _stats.FileLimitReached = true;
                    stack.Clear();
                    break;
                }

                var rel = RelativePath(_root, path);
                FileInfo info;
                try
                {
                    info = new FileInfo(path);
                }
                catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
                {
                    AddFailure(rel, "stat", ex);
                    continue;
                }
                if (info.Length > maxBytes)
                {
                    _stats.SkippedLargeFiles++;
                    continue;
                }

                string source;
                try
                {
                    source = File.ReadAllText(path);
                }
                catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
                {
                    AddFailure(rel, "read", ex);
                    continue;
                }

                try
                {
                    var tree = CSharpSyntaxTree.ParseText(source, parseOptions, path: path);
                    var root = tree.GetCompilationUnitRoot();
                    if (root.GetDiagnostics().Any(diagnostic => diagnostic.Severity == DiagnosticSeverity.Error))
                    {
                        _stats.ParseFailureCount++;
                    }
                    _files.Add(new SourceFile { Path = path, RelativePath = rel, Root = root });
                    _relativePathByTree[tree] = rel;
                    _stats.ParsedFiles++;
                }
                catch (Exception ex)
                {
                    _stats.ParseFailureCount++;
                    AddFailure(rel, "parse", ex);
                }
            }
        }
    }

    private static int DirectoryPriority(string? dirname)
    {
        return dirname is null ? 10 : dirname.ToLowerInvariant() switch
        {
            "src" => 0,
            "source" => 1,
            "server" => 2,
            "servers" => 2,
            "mcp" => 2,
            "tools" => 3,
            "tool" => 3,
            "lib" => 4,
            "app" => 5,
            _ => 10
        };
    }

    private bool ShouldSkipDir(string path)
    {
        var name = Path.GetFileName(path);
        if (_skipDirs.Contains(name))
        {
            return true;
        }
        if (_options.IncludeTests)
        {
            return false;
        }
        return name.Equals("test", StringComparison.OrdinalIgnoreCase) ||
               name.Equals("tests", StringComparison.OrdinalIgnoreCase) ||
               name.Equals("__tests__", StringComparison.OrdinalIgnoreCase) ||
               name.Equals("TestResults", StringComparison.OrdinalIgnoreCase);
    }

    private bool ShouldSkipFile(string path)
    {
        if (_options.IncludeTests)
        {
            return false;
        }
        var filename = Path.GetFileName(path);
        return filename.EndsWith("Test.cs", StringComparison.OrdinalIgnoreCase) ||
               filename.EndsWith("Tests.cs", StringComparison.OrdinalIgnoreCase) ||
               filename.Equals("AssemblyInfo.cs", StringComparison.OrdinalIgnoreCase);
    }

    private void AddFailure(string? filePath, string stage, Exception ex)
    {
        _failures.Add(new Failure
        {
            ServerName = _serverName,
            Language = Language,
            FilePath = filePath,
            Stage = stage,
            ErrorType = ex.GetType().Name,
            Error = ex.Message
        });
    }

    private void IndexMethodsAndConstants()
    {
        foreach (var file in _files)
        {
            foreach (var method in file.Root.DescendantNodes().OfType<MethodDeclarationSyntax>())
            {
                var containingType = ContainingTypeName(method);
                var info = new MethodInfo
                {
                    Name = method.Identifier.ValueText,
                    QualifiedName = string.IsNullOrWhiteSpace(containingType)
                        ? method.Identifier.ValueText
                        : containingType + "." + method.Identifier.ValueText,
                    Signature = MethodSignature(method),
                    ReturnText = NormalizeWhitespaceText(method.ReturnType.ToString()),
                    FilePath = file.RelativePath,
                    ContainingType = containingType,
                    Doc = XmlDocSummary(method),
                    Node = method
                };
                _methods.Add(info);
                if (!_methodsByName.TryGetValue(info.Name, out var values))
                {
                    values = new List<MethodInfo>();
                    _methodsByName[info.Name] = values;
                }
                values.Add(info);
            }

            foreach (var field in file.Root.DescendantNodes().OfType<FieldDeclarationSyntax>())
            {
                foreach (var variable in field.Declaration.Variables)
                {
                    if (variable.Initializer is null)
                    {
                        continue;
                    }
                    var value = StaticString(variable.Initializer.Value, null);
                    if (!string.IsNullOrWhiteSpace(value))
                    {
                        AddStringConstant(variable.Identifier.ValueText, value);
                    }
                }
            }
        }
    }

    private void AddStringConstant(string name, string value)
    {
        if (!_stringConstants.TryGetValue(name, out var values))
        {
            values = new List<string>();
            _stringConstants[name] = values;
        }
        values.Add(value);
    }

    private void IndexBuilderSignals()
    {
        foreach (var invocation in _files.SelectMany(file => file.Root.DescendantNodes().OfType<InvocationExpressionSyntax>()))
        {
            var name = InvocationName(invocation);
            if (string.Equals(name, "WithToolsFromAssembly", StringComparison.Ordinal))
            {
                _hasWithToolsFromAssembly = true;
            }
            if (string.Equals(name, "WithTools", StringComparison.Ordinal))
            {
                foreach (var typeName in InvocationGenericTypeNames(invocation))
                {
                    _registeredToolTypes.Add(typeName);
                }
                foreach (var arg in invocation.ArgumentList.Arguments)
                {
                    if (arg.Expression is TypeOfExpressionSyntax typeOfExpression)
                    {
                        var typeName = LastSegment(typeOfExpression.Type.ToString());
                        if (!string.IsNullOrWhiteSpace(typeName))
                        {
                            _registeredToolTypes.Add(typeName);
                        }
                    }
                }
            }
        }
    }

    private void IndexMatchHandlers()
    {
        foreach (var file in _files)
        {
            foreach (var statement in file.Root.DescendantNodes().OfType<SwitchStatementSyntax>())
            {
                foreach (var section in statement.Sections)
                {
                    var method = ResolveLikelyHandler(section);
                    if (method is null)
                    {
                        continue;
                    }
                    foreach (var label in section.Labels.OfType<CaseSwitchLabelSyntax>())
                    {
                        var toolName = StaticString(label.Value, null);
                        if (!string.IsNullOrWhiteSpace(toolName))
                        {
                            _matchHandlersByTool.TryAdd(toolName, method);
                        }
                    }
                }
            }

            foreach (var expression in file.Root.DescendantNodes().OfType<SwitchExpressionSyntax>())
            {
                foreach (var arm in expression.Arms)
                {
                    var method = ResolveLikelyHandler(arm.Expression);
                    if (method is null)
                    {
                        continue;
                    }
                    var toolName = arm.Pattern is ConstantPatternSyntax constantPattern
                        ? StaticString(constantPattern.Expression, null)
                        : null;
                    if (!string.IsNullOrWhiteSpace(toolName))
                    {
                        _matchHandlersByTool.TryAdd(toolName, method);
                    }
                }
            }

            foreach (var ifStatement in file.Root.DescendantNodes().OfType<IfStatementSyntax>())
            {
                var toolNames = ToolNamesFromCondition(ifStatement.Condition).ToList();
                if (toolNames.Count == 0)
                {
                    continue;
                }
                var method = ResolveLikelyHandler(ifStatement.Statement);
                if (method is null)
                {
                    continue;
                }
                foreach (var toolName in toolNames)
                {
                    _matchHandlersByTool.TryAdd(toolName, method);
                }
            }
        }
    }

    private IEnumerable<string> ToolNamesFromCondition(ExpressionSyntax expression)
    {
        if (expression is BinaryExpressionSyntax binary)
        {
            if (binary.IsKind(SyntaxKind.EqualsExpression))
            {
                var left = StaticString(binary.Left, null);
                var right = StaticString(binary.Right, null);
                if (!string.IsNullOrWhiteSpace(left) && LooksLikeToolNameAccess(binary.Right))
                {
                    yield return left;
                }
                if (!string.IsNullOrWhiteSpace(right) && LooksLikeToolNameAccess(binary.Left))
                {
                    yield return right;
                }
            }
            foreach (var value in ToolNamesFromCondition(binary.Left))
            {
                yield return value;
            }
            foreach (var value in ToolNamesFromCondition(binary.Right))
            {
                yield return value;
            }
        }
        else if (expression is ParenthesizedExpressionSyntax parenthesized)
        {
            foreach (var value in ToolNamesFromCondition(parenthesized.Expression))
            {
                yield return value;
            }
        }
    }

    private static bool LooksLikeToolNameAccess(ExpressionSyntax expression)
    {
        if (expression is MemberAccessExpressionSyntax member)
        {
            var name = member.Name.Identifier.ValueText;
            return name.Equals("Name", StringComparison.Ordinal) ||
                   name.Equals("ToolName", StringComparison.Ordinal) ||
                   name.Equals("Method", StringComparison.Ordinal);
        }
        if (expression is IdentifierNameSyntax identifier)
        {
            var name = identifier.Identifier.ValueText;
            return name.Equals("name", StringComparison.OrdinalIgnoreCase) ||
                   name.Equals("toolName", StringComparison.OrdinalIgnoreCase);
        }
        return false;
    }

    private MethodInfo? ResolveLikelyHandler(SyntaxNode node)
    {
        foreach (var invocation in node.DescendantNodesAndSelf().OfType<InvocationExpressionSyntax>())
        {
            var name = InvocationName(invocation);
            if (string.IsNullOrWhiteSpace(name) || _ignoredInvocationNames.Contains(name))
            {
                continue;
            }
            var method = UniqueMethodByName(name);
            if (method is not null)
            {
                return method;
            }
        }
        return null;
    }

    private MethodInfo? UniqueMethodByName(string name)
    {
        if (!_methodsByName.TryGetValue(name, out var values) || values.Count == 0)
        {
            return null;
        }
        if (values.Count == 1)
        {
            return values[0];
        }
        var nonTests = values.Where(method =>
            !method.FilePath.Contains("/test/", StringComparison.OrdinalIgnoreCase) &&
            !method.FilePath.Contains("/tests/", StringComparison.OrdinalIgnoreCase)).ToList();
        return nonTests.Count == 1 ? nonTests[0] : null;
    }

    private IEnumerable<ToolRecord> ExtractAttributeTools()
    {
        foreach (var method in _methods)
        {
            var attributes = AllAttributes(method.Node).ToList();
            var mcpServerToolAttribute = attributes.FirstOrDefault(attribute => IsAttribute(attribute, "McpServerTool"));
            var mcpToolAttribute = mcpServerToolAttribute
                ?? attributes.FirstOrDefault(attribute => IsAttribute(attribute, "McpTool"));
            if (mcpToolAttribute is null)
            {
                continue;
            }

            var toolName = AttributeNamedString(mcpToolAttribute, _nameKeys, expr => StaticString(expr, method))
                           ?? AttributeFirstPositionalString(mcpToolAttribute, expr => StaticString(expr, method))
                           ?? method.Name;
            var descriptionAttribute = attributes.FirstOrDefault(attribute => IsAttribute(attribute, "Description"));
            var description = descriptionAttribute is null
                ? null
                : AttributeFirstPositionalString(descriptionAttribute, expr => StaticString(expr, method));
            description ??= AttributeNamedString(mcpToolAttribute, _descriptionKeys, expr => StaticString(expr, method));
            description ??= AttributePositionalString(mcpToolAttribute, 1, expr => StaticString(expr, method));
            var usedDoc = false;
            if (string.IsNullOrWhiteSpace(description))
            {
                description = method.Doc;
                usedDoc = !string.IsNullOrWhiteSpace(description);
            }

            var confidence = AttributeToolConfidence(method);
            var pattern = mcpServerToolAttribute is null
                ? "csharp_mcp_tool_attribute"
                : usedDoc ? "csharp_mcp_server_tool_attribute_doc" : "csharp_mcp_server_tool_attribute";
            yield return MakeRecord(
                toolName,
                description,
                method.Signature,
                method.ReturnText,
                method.FilePath,
                method.Node,
                pattern,
                confidence);
        }
    }

    private IEnumerable<ToolRecord> ExtractMcpToolTriggerTools()
    {
        foreach (var method in _methods)
        {
            foreach (var parameter in method.Node.ParameterList.Parameters)
            {
                foreach (var attribute in AllAttributes(parameter))
                {
                    if (!IsAttribute(attribute, "McpToolTrigger"))
                    {
                        continue;
                    }

                    var toolName = AttributeNamedString(attribute, _nameKeys, expr => StaticString(expr, method))
                                   ?? AttributeFirstPositionalString(attribute, expr => StaticString(expr, method))
                                   ?? method.Name;
                    var description = AttributeNamedString(attribute, _descriptionKeys, expr => StaticString(expr, method))
                                      ?? AttributePositionalString(attribute, 1, expr => StaticString(expr, method))
                                      ?? method.Doc;
                    if (string.IsNullOrWhiteSpace(toolName))
                    {
                        continue;
                    }

                    yield return MakeRecord(
                        toolName,
                        description,
                        method.Signature,
                        method.ReturnText,
                        method.FilePath,
                        method.Node,
                        "csharp_mcp_tool_trigger_attribute",
                        "high");
                }
            }
        }
    }

    private string AttributeToolConfidence(MethodInfo method)
    {
        var typeNode = method.Node.Ancestors().OfType<TypeDeclarationSyntax>().FirstOrDefault();
        var hasToolType = typeNode is not null && AllAttributes(typeNode).Any(attribute => IsAttribute(attribute, "McpServerToolType"));
        var typeName = typeNode?.Identifier.ValueText ?? "";
        if (hasToolType || _hasWithToolsFromAssembly || _registeredToolTypes.Contains(typeName))
        {
            return "high";
        }
        return "high";
    }

    private IEnumerable<ToolRecord> ExtractMcpServerToolCreateTools()
    {
        foreach (var invocation in _files.SelectMany(file => file.Root.DescendantNodes().OfType<InvocationExpressionSyntax>()))
        {
            if (!IsMcpServerToolCreate(invocation))
            {
                continue;
            }
            if (invocation.ArgumentList.Arguments.Count == 0)
            {
                continue;
            }

            var handlerExpression = invocation.ArgumentList.Arguments[0].Expression;
            var method = ResolveMethodGroup(handlerExpression);
            string? lambdaSignature = handlerExpression switch
            {
                ParenthesizedLambdaExpressionSyntax lambda => LambdaSignature(lambda),
                SimpleLambdaExpressionSyntax lambda => LambdaSignature(lambda),
                AnonymousMethodExpressionSyntax anonymous => LambdaSignature(anonymous),
                _ => null
            };

            var optionsCreation = invocation.ArgumentList.Arguments
                .Skip(1)
                .Select(argument => argument.Expression)
                .OfType<ObjectCreationExpressionSyntax>()
                .FirstOrDefault();

            var implicitOptionsCreation = invocation.ArgumentList.Arguments
                .Skip(1)
                .Select(argument => argument.Expression)
                .OfType<ImplicitObjectCreationExpressionSyntax>()
                .FirstOrDefault();

            var optionAssignments = optionsCreation is not null
                ? InitializerAssignments(optionsCreation).ToList()
                : implicitOptionsCreation is not null
                    ? InitializerAssignments(implicitOptionsCreation).ToList()
                    : new List<AssignmentExpressionSyntax>();

            var toolName = FirstAssignmentString(optionAssignments, _nameKeys, expr => StaticString(expr, method))
                           ?? method?.Name;
            var description = FirstAssignmentString(optionAssignments, _descriptionKeys, expr => StaticString(expr, method))
                              ?? method?.Doc;

            if (string.IsNullOrWhiteSpace(toolName))
            {
                continue;
            }

            yield return MakeRecord(
                toolName,
                description,
                method?.Signature ?? lambdaSignature,
                method?.ReturnText,
                method?.FilePath ?? RelPathFor(invocation),
                (SyntaxNode?)method?.Node ?? invocation,
                "csharp_mcp_tool_create",
                method is not null ? "high" : "medium");
        }
    }

    private MethodInfo? ResolveMethodGroup(ExpressionSyntax expression)
    {
        expression = UnwrapExpression(expression);
        var name = expression switch
        {
            IdentifierNameSyntax identifier => identifier.Identifier.ValueText,
            MemberAccessExpressionSyntax member => member.Name.Identifier.ValueText,
            _ => null
        };
        return string.IsNullOrWhiteSpace(name) ? null : UniqueMethodByName(name);
    }

    private static string LambdaSignature(ParenthesizedLambdaExpressionSyntax lambda)
    {
        return NormalizeWhitespaceText("lambda " + lambda.ParameterList);
    }

    private static string LambdaSignature(SimpleLambdaExpressionSyntax lambda)
    {
        return NormalizeWhitespaceText("lambda (" + lambda.Parameter.Identifier.ValueText + ")");
    }

    private static string LambdaSignature(AnonymousMethodExpressionSyntax anonymous)
    {
        return NormalizeWhitespaceText("delegate " + anonymous.ParameterList);
    }

    private static string? LambdaSignatureFor(ExpressionSyntax expression)
    {
        expression = UnwrapExpression(expression);
        return expression switch
        {
            ParenthesizedLambdaExpressionSyntax lambda => LambdaSignature(lambda),
            SimpleLambdaExpressionSyntax lambda => LambdaSignature(lambda),
            AnonymousMethodExpressionSyntax anonymous => LambdaSignature(anonymous),
            _ => null
        };
    }

    private IEnumerable<ToolRecord> ExtractCommandRouterRegistrationTools()
    {
        foreach (var invocation in _files.SelectMany(file => file.Root.DescendantNodes().OfType<InvocationExpressionSyntax>()))
        {
            if (!IsCommandRouterRegisterInvocation(invocation) || invocation.ArgumentList.Arguments.Count < 2)
            {
                continue;
            }

            var context = MethodForNode(invocation);
            var arguments = invocation.ArgumentList.Arguments;
            var toolName = StaticString(arguments[0].Expression, context);
            if (string.IsNullOrWhiteSpace(toolName))
            {
                continue;
            }

            MethodInfo? handler = null;
            string? lambdaSignature = null;
            var handlerIndex = -1;
            for (var index = 1; index < arguments.Count; index++)
            {
                handler = ResolveMethodGroup(arguments[index].Expression);
                if (handler is not null)
                {
                    handlerIndex = index;
                    break;
                }

                lambdaSignature = LambdaSignatureFor(arguments[index].Expression);
                if (!string.IsNullOrWhiteSpace(lambdaSignature))
                {
                    handlerIndex = index;
                    break;
                }
            }

            if (handlerIndex < 0)
            {
                continue;
            }

            string? description = null;
            for (var index = 1; index < handlerIndex; index++)
            {
                var value = StaticString(arguments[index].Expression, context);
                if (!string.IsNullOrWhiteSpace(value))
                {
                    description = value;
                }
            }

            yield return MakeRecord(
                toolName,
                description,
                handler?.Signature ?? lambdaSignature,
                handler?.ReturnText,
                handler?.FilePath ?? RelPathFor(invocation),
                (SyntaxNode?)handler?.Node ?? invocation,
                "csharp_command_router_registration",
                handler is not null ? "high" : "medium");
        }
    }

    private IEnumerable<ToolRecord> ExtractObjectTools()
    {
        foreach (var creation in _files.SelectMany(file => file.Root.DescendantNodes().OfType<ObjectCreationExpressionSyntax>()))
        {
            var typeName = LastSegment(creation.Type.ToString());
            if (!IsToolTypeName(typeName, _toolStructNames))
            {
                continue;
            }
            var assignments = InitializerAssignments(creation).ToList();
            if (assignments.Count == 0)
            {
                continue;
            }

            var method = MethodForNode(creation);
            var toolName = FirstAssignmentString(assignments, _nameKeys, expr => StaticString(expr, method));
            var description = FirstAssignmentString(assignments, _descriptionKeys, expr => StaticString(expr, method));
            if (string.IsNullOrWhiteSpace(toolName))
            {
                continue;
            }

            var handler = _matchHandlersByTool.TryGetValue(toolName, out var value) ? value : null;
            var pattern = IsInsideListToolsHandler(creation)
                ? "csharp_mcp_handlers_list_tools"
                : "csharp_tool_definition_object";

            yield return MakeRecord(
                toolName,
                description,
                handler?.Signature,
                handler?.ReturnText,
                handler?.FilePath ?? RelPathFor(creation),
                (SyntaxNode?)handler?.Node ?? creation,
                pattern,
                handler is not null ? "medium" : "low");
        }
    }

    private IEnumerable<ToolRecord> ExtractConstructorTools()
    {
        foreach (var creation in _files.SelectMany(file => file.Root.DescendantNodes().OfType<ObjectCreationExpressionSyntax>()))
        {
            var typeName = LastSegment(creation.Type.ToString());
            if (!IsToolTypeName(typeName, _toolStructNames))
            {
                continue;
            }
            if (creation.ArgumentList is null || creation.ArgumentList.Arguments.Count < 2)
            {
                continue;
            }

            var method = MethodForNode(creation);
            var toolName = StaticString(creation.ArgumentList.Arguments[0].Expression, method);
            var description = StaticString(creation.ArgumentList.Arguments[1].Expression, method);
            if (string.IsNullOrWhiteSpace(toolName) || string.IsNullOrWhiteSpace(description))
            {
                continue;
            }

            var handler = _matchHandlersByTool.TryGetValue(toolName, out var value) ? value : null;
            yield return MakeRecord(
                toolName,
                description,
                handler?.Signature,
                handler?.ReturnText,
                handler?.FilePath ?? RelPathFor(creation),
                (SyntaxNode?)handler?.Node ?? creation,
                "csharp_tool_definition_constructor",
                handler is not null ? "medium" : "low");
        }
    }

    private IEnumerable<ToolRecord> ExtractInheritanceTools()
    {
        foreach (var type in _files.SelectMany(file => file.Root.DescendantNodes().OfType<ClassDeclarationSyntax>()))
        {
            if (type.BaseList is null)
            {
                continue;
            }
            var derivesFromTool = type.BaseList.Types
                .Select(baseType => LastSegment(baseType.Type.ToString()))
                .Any(baseName => _toolBaseNames.Contains(baseName));
            if (!derivesFromTool)
            {
                continue;
            }

            var toolName = ExtractPropertyString(type, _nameKeys);
            var description = ExtractPropertyString(type, _descriptionKeys);
            foreach (var constructor in type.Members.OfType<ConstructorDeclarationSyntax>())
            {
                if (constructor.Initializer is null ||
                    !constructor.Initializer.IsKind(SyntaxKind.BaseConstructorInitializer) ||
                    constructor.Initializer.ArgumentList.Arguments.Count < 2)
                {
                    continue;
                }
                toolName ??= StaticString(constructor.Initializer.ArgumentList.Arguments[0].Expression, null);
                description ??= StaticString(constructor.Initializer.ArgumentList.Arguments[1].Expression, null);
            }

            toolName ??= type.Identifier.ValueText;
            description ??= XmlDocSummary(type);
            var entryMethod = type.Members
                .OfType<MethodDeclarationSyntax>()
                .Where(method => _executeMethodNames.Contains(method.Identifier.ValueText, StringComparer.Ordinal))
                .Select(method => MethodInfoFor(method))
                .FirstOrDefault(method => method is not null);

            yield return MakeRecord(
                toolName,
                description,
                entryMethod?.Signature,
                entryMethod?.ReturnText,
                entryMethod?.FilePath ?? RelPathFor(type),
                (SyntaxNode?)entryMethod?.Node ?? type,
                "csharp_mcp_tool_inheritance",
                entryMethod is not null ? "medium" : "low");
        }
    }

    private string? ExtractPropertyString(ClassDeclarationSyntax type, IEnumerable<string> keys)
    {
        foreach (var key in keys)
        {
            foreach (var property in type.Members.OfType<PropertyDeclarationSyntax>())
            {
                if (!string.Equals(property.Identifier.ValueText, key, StringComparison.Ordinal) &&
                    !string.Equals(property.Identifier.ValueText, key, StringComparison.OrdinalIgnoreCase))
                {
                    continue;
                }
                if (property.ExpressionBody is not null)
                {
                    var value = StaticString(property.ExpressionBody.Expression, null);
                    if (!string.IsNullOrWhiteSpace(value))
                    {
                        return value;
                    }
                }
                foreach (var returnStatement in property.AccessorList?.Accessors
                             .SelectMany(accessor => accessor.Body?.DescendantNodes().OfType<ReturnStatementSyntax>() ?? Enumerable.Empty<ReturnStatementSyntax>())
                         ?? Enumerable.Empty<ReturnStatementSyntax>())
                {
                    var value = StaticString(returnStatement.Expression, null);
                    if (!string.IsNullOrWhiteSpace(value))
                    {
                        return value;
                    }
                }
            }
        }
        return null;
    }

    private MethodInfo? MethodInfoFor(MethodDeclarationSyntax method)
    {
        return _methods.FirstOrDefault(info => ReferenceEquals(info.Node, method));
    }

    private MethodInfo? MethodForNode(SyntaxNode node)
    {
        var method = node.AncestorsAndSelf().OfType<MethodDeclarationSyntax>().FirstOrDefault();
        return method is null ? null : MethodInfoFor(method);
    }

    private string RelPathFor(SyntaxNode node)
    {
        return _relativePathByTree.TryGetValue(node.SyntaxTree, out var rel) ? rel : SlashPath(node.SyntaxTree.FilePath);
    }

    private string? StaticString(ExpressionSyntax? expression, MethodInfo? context)
    {
        if (expression is null)
        {
            return null;
        }
        return StaticString(expression, context, new HashSet<string>(StringComparer.Ordinal));
    }

    private string? StaticString(ExpressionSyntax expression, MethodInfo? context, HashSet<string> seen)
    {
        expression = UnwrapExpression(expression);
        switch (expression)
        {
            case LiteralExpressionSyntax literal when literal.IsKind(SyntaxKind.StringLiteralExpression):
                return literal.Token.ValueText;
            case InterpolatedStringExpressionSyntax interpolated:
                return StaticInterpolatedString(interpolated);
            case BinaryExpressionSyntax binary when binary.IsKind(SyntaxKind.AddExpression):
            {
                var left = StaticString(binary.Left, context, seen);
                var right = StaticString(binary.Right, context, seen);
                return left is not null && right is not null ? left + right : null;
            }
            case IdentifierNameSyntax identifier:
                return StaticStringIdentifier(identifier.Identifier.ValueText, context, expression.SpanStart, seen);
            case MemberAccessExpressionSyntax member:
                return StaticStringIdentifier(member.Name.Identifier.ValueText, context, expression.SpanStart, seen);
            case InvocationExpressionSyntax invocation:
                return StaticStringInvocation(invocation, context, seen);
            case ConditionalExpressionSyntax conditional:
            {
                var whenTrue = StaticString(conditional.WhenTrue, context, seen);
                var whenFalse = StaticString(conditional.WhenFalse, context, seen);
                return whenTrue is not null && whenTrue == whenFalse ? whenTrue : null;
            }
            default:
                return null;
        }
    }

    private static ExpressionSyntax UnwrapExpression(ExpressionSyntax expression)
    {
        var current = expression;
        while (true)
        {
            current = current switch
            {
                ParenthesizedExpressionSyntax parenthesized => parenthesized.Expression,
                CastExpressionSyntax cast => cast.Expression,
                AwaitExpressionSyntax awaitExpression => awaitExpression.Expression,
                _ => current
            };
            if (current is not ParenthesizedExpressionSyntax and not CastExpressionSyntax and not AwaitExpressionSyntax)
            {
                return current;
            }
        }
    }

    private string? StaticInterpolatedString(InterpolatedStringExpressionSyntax interpolated)
    {
        var builder = new StringBuilder();
        foreach (var content in interpolated.Contents)
        {
            if (content is InterpolatedStringTextSyntax text)
            {
                builder.Append(text.TextToken.ValueText);
            }
            else
            {
                return null;
            }
        }
        return builder.ToString();
    }

    private string? StaticStringInvocation(InvocationExpressionSyntax invocation, MethodInfo? context, HashSet<string> seen)
    {
        var name = InvocationName(invocation);
        if (string.Equals(name, "nameof", StringComparison.Ordinal) && invocation.ArgumentList.Arguments.Count == 1)
        {
            return LastSegment(invocation.ArgumentList.Arguments[0].Expression.ToString());
        }
        if (string.Equals(name, "Concat", StringComparison.Ordinal) && invocation.ArgumentList.Arguments.Count > 0)
        {
            var values = new List<string>();
            foreach (var arg in invocation.ArgumentList.Arguments)
            {
                var value = StaticString(arg.Expression, context, seen);
                if (value is null)
                {
                    return null;
                }
                values.Add(value);
            }
            return string.Concat(values);
        }
        return null;
    }

    private string? StaticStringIdentifier(string identifier, MethodInfo? context, int beforeSpanStart, HashSet<string> seen)
    {
        if (!seen.Add(identifier))
        {
            return null;
        }
        if (context is not null)
        {
            var local = StaticLocalString(identifier, context, beforeSpanStart, seen);
            if (!string.IsNullOrWhiteSpace(local))
            {
                return local;
            }
        }
        if (_stringConstants.TryGetValue(identifier, out var values) && values.Distinct(StringComparer.Ordinal).Take(2).Count() == 1)
        {
            return values[0];
        }
        return null;
    }

    private string? StaticLocalString(string identifier, MethodInfo context, int beforeSpanStart, HashSet<string> seen)
    {
        foreach (var local in context.Node.DescendantNodes().OfType<LocalDeclarationStatementSyntax>())
        {
            if (local.SpanStart > beforeSpanStart)
            {
                continue;
            }
            foreach (var variable in local.Declaration.Variables)
            {
                if (!string.Equals(variable.Identifier.ValueText, identifier, StringComparison.Ordinal) ||
                    variable.Initializer is null)
                {
                    continue;
                }
                var value = StaticString(variable.Initializer.Value, context, seen);
                if (!string.IsNullOrWhiteSpace(value))
                {
                    return value;
                }
            }
        }
        return null;
    }

    private ToolRecord MakeRecord(
        string toolName,
        string? description,
        string? signature,
        string? returnText,
        string filePath,
        SyntaxNode node,
        string pattern,
        string confidence)
    {
        return new ToolRecord
        {
            ServerName = _serverName,
            ToolName = toolName,
            Description = description,
            Signature = signature,
            ReturnText = returnText,
            Language = Language,
            FilePath = filePath,
            Line = LineOf(node),
            EndLine = EndLineOf(node),
            Pattern = pattern,
            Confidence = confidence
        };
    }

    private Dictionary<string, int> PatternCounts(IEnumerable<ToolRecord> tools)
    {
        var result = _patternNames.ToDictionary(pattern => pattern, _ => 0, StringComparer.Ordinal);
        foreach (var tool in tools)
        {
            if (!result.ContainsKey(tool.Pattern))
            {
                result[tool.Pattern] = 0;
            }
            result[tool.Pattern]++;
        }
        return result;
    }

    private List<ToolRecord> DeduplicateTools(IEnumerable<ToolRecord> tools)
    {
        var selected = new Dictionary<string, ToolRecord>(StringComparer.Ordinal);
        foreach (var tool in tools)
        {
            if (string.IsNullOrWhiteSpace(tool.ToolName))
            {
                continue;
            }
            var key = _serverName + "::" + tool.ToolName;
            if (!selected.TryGetValue(key, out var existing) || ToolScore(tool) > ToolScore(existing))
            {
                selected[key] = tool;
            }
        }
        return selected.Values
            .OrderBy(tool => tool.FilePath, StringComparer.OrdinalIgnoreCase)
            .ThenBy(tool => tool.Line)
            .ThenBy(tool => tool.ToolName, StringComparer.Ordinal)
            .ToList();
    }

    private static int ToolScore(ToolRecord tool)
    {
        var score = tool.Confidence switch
        {
            "high" => 300,
            "medium" => 200,
            "low" => 100,
            _ => 0
        };
        if (!string.IsNullOrWhiteSpace(tool.Description))
        {
            score += 30;
        }
        if (!string.IsNullOrWhiteSpace(tool.Signature))
        {
            score += 20;
        }
        if (!string.IsNullOrWhiteSpace(tool.ReturnText))
        {
            score += 10;
        }
        return score;
    }
}
