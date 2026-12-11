/*
[redacted non-English text]:
  [redacted non-English text] Java MCP Server [redacted non-English text]，[redacted non-English text] JavaParser [redacted non-English text] .java [redacted non-English text] AST [redacted non-English text]，
  [redacted non-English text] MCP Tool，[redacted non-English text] Tool Entry Function，[redacted non-English text]:
    server_name / tool_name / description / signature / return

[redacted non-English text]:
  1. [redacted non-English text] JDK 11 [redacted non-English text]，[redacted non-English text] java [redacted non-English text]。
  2. [redacted non-English text] Maven，[redacted non-English text] G:\java_mcp_tool_parser [redacted non-English text]:
       mvn package -DskipTests
     [redacted non-English text]:
       G:\java_mcp_tool_parser\target\java-mcp-tool-parser.jar
  3. [redacted non-English text] MCP Server [redacted non-English text]；[redacted non-English text] parser [redacted non-English text]、[redacted non-English text]、
     [redacted non-English text]。

[redacted non-English text]:
  [redacted non-English text] parser [redacted non-English text]:
    java -jar G:\java_mcp_tool_parser\target\java-mcp-tool-parser.jar --check-deps

  [redacted non-English text] Java MCP Server [redacted non-English text]:
    java -jar G:\java_mcp_tool_parser\target\java-mcp-tool-parser.jar --project-dir G:\servers\demo

  [redacted non-English text]:
    java -jar G:\java_mcp_tool_parser\target\java-mcp-tool-parser.jar --project-dir G:\servers\demo --include-tests

[redacted non-English text]:
  --check-deps
      [redacted non-English text] JavaParser parser [redacted non-English text]，[redacted non-English text]。
  --project-dir PATH
      [redacted non-English text] MCP Server [redacted non-English text]。[redacted non-English text] --check-deps [redacted non-English text]。
  --include-tests
      [redacted non-English text] src/test、test/tests [redacted non-English text] *Test.java、*Tests.java；
      [redacted non-English text]。

[redacted non-English text]:
  [redacted non-English text] stdout [redacted non-English text] JSON [redacted non-English text]，[redacted non-English text] tools.java、stats.java、failures、pattern_names [redacted non-English text]。
  [redacted non-English text] java_mcp_tool_extractor.py [redacted non-English text]，[redacted non-English text]。
*/

package io.modelcontextprotocol.staticanalysis;

import com.github.javaparser.ParseProblemException;
import com.github.javaparser.ParserConfiguration;
import com.github.javaparser.StaticJavaParser;
import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.body.ClassOrInterfaceDeclaration;
import com.github.javaparser.ast.body.ConstructorDeclaration;
import com.github.javaparser.ast.body.FieldDeclaration;
import com.github.javaparser.ast.body.MethodDeclaration;
import com.github.javaparser.ast.body.Parameter;
import com.github.javaparser.ast.body.TypeDeclaration;
import com.github.javaparser.ast.body.VariableDeclarator;
import com.github.javaparser.ast.expr.AnnotationExpr;
import com.github.javaparser.ast.expr.BinaryExpr;
import com.github.javaparser.ast.expr.CastExpr;
import com.github.javaparser.ast.expr.ConditionalExpr;
import com.github.javaparser.ast.expr.EnclosedExpr;
import com.github.javaparser.ast.expr.Expression;
import com.github.javaparser.ast.expr.FieldAccessExpr;
import com.github.javaparser.ast.expr.LambdaExpr;
import com.github.javaparser.ast.expr.MarkerAnnotationExpr;
import com.github.javaparser.ast.expr.MemberValuePair;
import com.github.javaparser.ast.expr.MethodCallExpr;
import com.github.javaparser.ast.expr.MethodReferenceExpr;
import com.github.javaparser.ast.expr.NameExpr;
import com.github.javaparser.ast.expr.NormalAnnotationExpr;
import com.github.javaparser.ast.expr.ObjectCreationExpr;
import com.github.javaparser.ast.expr.SingleMemberAnnotationExpr;
import com.github.javaparser.ast.expr.StringLiteralExpr;
import com.github.javaparser.ast.expr.SwitchExpr;
import com.github.javaparser.ast.expr.TextBlockLiteralExpr;
import com.github.javaparser.ast.nodeTypes.NodeWithAnnotations;
import com.github.javaparser.ast.nodeTypes.NodeWithJavadoc;
import com.github.javaparser.ast.stmt.BlockStmt;
import com.github.javaparser.ast.stmt.IfStmt;
import com.github.javaparser.ast.stmt.ReturnStmt;
import com.github.javaparser.ast.stmt.Statement;
import com.github.javaparser.ast.stmt.SwitchEntry;
import com.github.javaparser.ast.stmt.SwitchStmt;
import com.github.javaparser.ast.type.Type;

import java.io.IOException;
import java.io.OutputStreamWriter;
import java.io.PrintWriter;
import java.nio.charset.StandardCharsets;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.IdentityHashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;

public final class JavaMcpToolParser {
    private static final String LANGUAGE = "java";
    private static final String PARSER_BACKEND = "javaparser_ast_mcp_v2";

    private static final List<String> PATTERN_NAMES = Collections.unmodifiableList(Arrays.asList(
        "java_mcp_tool_annotation",
        "java_spring_tool_annotation",
        "java_sync_tool_spec_builder",
        "java_async_tool_spec_builder",
        "java_tool_spec_constructor",
        "java_add_tool_registration",
        "java_tool_method_registration",
        "java_tool_call_registration",
        "java_list_tools_dispatch"
    ));

    private static final Set<String> SKIP_DIRS = setOf(
        "$recycle.bin",
        ".git",
        ".hg",
        ".svn",
        ".gradle",
        ".mvn",
        ".idea",
        ".vscode",
        "target",
        "build",
        "out",
        "bin",
        "node_modules",
        "vendor",
        "vendors"
    );

    private static final Set<String> TOOL_TYPES = setOf(
        "Tool",
        "McpTool",
        "McpSchema.Tool",
        "ToolDefinition",
        "ToolInfo",
        "ToolSpec",
        "ToolMetadata"
    );

    private static final Set<String> SPEC_TYPES = setOf(
        "SyncToolSpecification",
        "AsyncToolSpecification",
        "McpServerFeatures.SyncToolSpecification",
        "McpServerFeatures.AsyncToolSpecification"
    );

    private static final Set<String> NAME_KEYS = setOf(
        "name",
        "value",
        "toolName",
        "tool_name",
        "id",
        "Name",
        "ToolName"
    );

    private static final Set<String> DESCRIPTION_KEYS = setOf(
        "description",
        "toolDescription",
        "summary",
        "help",
        "helpText",
        "Description",
        "ToolDescription",
        "Summary"
    );

    private static final Set<String> IGNORED_INVOCATION_NAMES = setOf(
        "builder",
        "build",
        "description",
        "inputSchema",
        "schema",
        "tool",
        "tools",
        "addTool",
        "toolCall",
        "callHandler",
        "handler",
        "withTool",
        "withCallHandler",
        "of",
        "from",
        "ok",
        "error",
        "success",
        "toString",
        "get",
        "getName",
        "name",
        "equals",
        "equalsIgnoreCase",
        "just",
        "fromCallable",
        "block"
    );

    private JavaMcpToolParser() {
    }

    public static void main(String[] args) {
        Options options;
        try {
            options = Options.parse(args);
            configureParser();
            if (options.checkDeps) {
                Map<String, Object> result = new LinkedHashMap<String, Object>();
                result.put("ok", Boolean.TRUE);
                result.put("parser", "javaparser_java");
                result.put("language", LANGUAGE);
                result.put("runtime", System.getProperty("java.version"));
                result.put("parser_backend", PARSER_BACKEND);
                writeJson(result);
                return;
            }
            options.validate();
            ProjectAnalyzer analyzer = new ProjectAnalyzer(options);
            writeJson(analyzer.analyze());
        } catch (Exception ex) {
            ex.printStackTrace(System.err);
            System.exit(1);
        }
    }

    private static void configureParser() {
        ParserConfiguration configuration = new ParserConfiguration();
        configuration.setLanguageLevel(ParserConfiguration.LanguageLevel.BLEEDING_EDGE);
        configuration.setLexicalPreservationEnabled(false);
        StaticJavaParser.setConfiguration(configuration);
    }

    private static void writeJson(Object value) {
        PrintWriter writer = new PrintWriter(new OutputStreamWriter(System.out, StandardCharsets.UTF_8), true);
        writer.println(Json.write(value));
    }

    private static Set<String> setOf(String... values) {
        return new LinkedHashSet<String>(Arrays.asList(values));
    }

    private static String normalizeWhitespace(String text) {
        if (text == null) {
            return null;
        }
        StringBuilder builder = new StringBuilder();
        boolean inWhitespace = false;
        for (int index = 0; index < text.length(); index++) {
            char ch = text.charAt(index);
            if (Character.isWhitespace(ch)) {
                if (!inWhitespace && builder.length() > 0) {
                    builder.append(' ');
                }
                inWhitespace = true;
                continue;
            }
            builder.append(ch);
            inWhitespace = false;
        }
        return builder.toString().trim();
    }

    private static String slashPath(Path path) {
        return path.toAbsolutePath().normalize().toString().replace('\\', '/');
    }

    private static String relativePath(Path root, Path path) {
        try {
            return root.toAbsolutePath().normalize().relativize(path.toAbsolutePath().normalize()).toString().replace('\\', '/');
        } catch (IllegalArgumentException ex) {
            return slashPath(path);
        }
    }

    private static int lineOf(Node node) {
        return node.getBegin().map(position -> position.line).orElse(0);
    }

    private static int endLineOf(Node node) {
        return node.getEnd().map(position -> position.line).orElse(lineOf(node));
    }

    private static String lastSegment(String text) {
        if (text == null) {
            return "";
        }
        String value = text.trim();
        String[] separators = {".", "$", "::"};
        for (String separator : separators) {
            int index = value.lastIndexOf(separator);
            if (index >= 0) {
                value = value.substring(index + separator.length());
            }
        }
        int stop = -1;
        char[] chars = {'<', '(', '{', '[', ' ', '\n', '\r', '\t', '?'};
        for (char ch : chars) {
            int index = value.indexOf(ch);
            if (index >= 0 && (stop < 0 || index < stop)) {
                stop = index;
            }
        }
        if (stop >= 0) {
            value = value.substring(0, stop);
        }
        return value.replace("&", "").replace("*", "").trim();
    }

    private static String inferToolPrefix(String serverName) {
        if (serverName == null || serverName.trim().isEmpty()) {
            return null;
        }
        String base = serverName;
        int separator = base.indexOf("__");
        if (separator > 0) {
            base = base.substring(0, separator);
        }
        String lower = base.toLowerCase(Locale.ROOT);
        if (!lower.contains("cdata")) {
            return null;
        }

        String[] suffixes = {
            "-mcp-server-by-cdata",
            "-mcp-server",
            "-mcp",
            "-(cdata)",
            "-cdata"
        };
        for (String suffix : suffixes) {
            if (lower.endsWith(suffix)) {
                base = base.substring(0, base.length() - suffix.length());
                break;
            }
        }
        lower = base.toLowerCase(Locale.ROOT);
        if (lower.startsWith("cdata-")) {
            base = base.substring("cdata-".length());
        }

        StringBuilder prefix = new StringBuilder();
        for (int index = 0; index < base.length(); index++) {
            char ch = Character.toLowerCase(base.charAt(index));
            if (Character.isLetterOrDigit(ch)) {
                prefix.append(ch);
            }
        }
        return prefix.length() == 0 ? null : prefix.toString();
    }

    private static String simpleAnnotationName(AnnotationExpr annotation) {
        String value = lastSegment(annotation.getNameAsString());
        String suffix = "Annotation";
        if (value.endsWith(suffix) && value.length() > suffix.length()) {
            value = value.substring(0, value.length() - suffix.length());
        }
        return value;
    }

    private static boolean isAnnotation(AnnotationExpr annotation, String name) {
        return simpleAnnotationName(annotation).equals(name);
    }

    private static Optional<AnnotationExpr> firstAnnotation(NodeWithAnnotations<?> node, String name) {
        for (AnnotationExpr annotation : node.getAnnotations()) {
            if (isAnnotation(annotation, name)) {
                return Optional.of(annotation);
            }
        }
        return Optional.empty();
    }

    private static String annotationNamedString(AnnotationExpr annotation, Set<String> keys, StaticStringResolver resolver) {
        if (!(annotation instanceof NormalAnnotationExpr)) {
            return null;
        }
        NormalAnnotationExpr normal = (NormalAnnotationExpr) annotation;
        for (MemberValuePair pair : normal.getPairs()) {
            if (!containsIgnoreCase(keys, pair.getNameAsString())) {
                continue;
            }
            String value = resolver.resolve(pair.getValue());
            if (value != null && !value.trim().isEmpty()) {
                return value;
            }
        }
        return null;
    }

    private static String annotationSingleMemberString(AnnotationExpr annotation, StaticStringResolver resolver) {
        if (annotation instanceof SingleMemberAnnotationExpr) {
            String value = resolver.resolve(((SingleMemberAnnotationExpr) annotation).getMemberValue());
            if (value != null && !value.trim().isEmpty()) {
                return value;
            }
        }
        return null;
    }

    private static String javadocSummary(NodeWithJavadoc<?> node) {
        return node.getJavadoc()
            .map(javadoc -> normalizeWhitespace(javadoc.getDescription().toText()))
            .filter(text -> !text.isEmpty())
            .orElse(null);
    }

    private static boolean containsIgnoreCase(Set<String> values, String key) {
        for (String value : values) {
            if (value.equals(key) || value.equalsIgnoreCase(key)) {
                return true;
            }
        }
        return false;
    }

    private static String methodSignature(MethodDeclaration method) {
        List<String> parts = new ArrayList<String>();
        String modifiers = modifiersToString(method.getModifiers());
        if (!modifiers.isEmpty()) {
            parts.add(modifiers);
        }
        if (!method.getTypeParameters().isEmpty()) {
            parts.add("<" + joinNodes(method.getTypeParameters()) + ">");
        }
        parts.add(method.getType().toString());
        parts.add(method.getNameAsString() + "(" + parameterList(method.getParameters()) + ")");
        if (!method.getThrownExceptions().isEmpty()) {
            parts.add("throws " + joinNodes(method.getThrownExceptions()));
        }
        return normalizeWhitespace(String.join(" ", parts));
    }

    private static String constructorSignature(ConstructorDeclaration constructor) {
        List<String> parts = new ArrayList<String>();
        String modifiers = modifiersToString(constructor.getModifiers());
        if (!modifiers.isEmpty()) {
            parts.add(modifiers);
        }
        parts.add(constructor.getNameAsString() + "(" + parameterList(constructor.getParameters()) + ")");
        if (!constructor.getThrownExceptions().isEmpty()) {
            parts.add("throws " + joinNodes(constructor.getThrownExceptions()));
        }
        return normalizeWhitespace(String.join(" ", parts));
    }

    private static String parameterList(List<Parameter> parameters) {
        List<String> values = new ArrayList<String>();
        for (Parameter parameter : parameters) {
            String type = parameter.getType().toString();
            if (parameter.isVarArgs() && !type.endsWith("...")) {
                type = type + "...";
            }
            values.add(normalizeWhitespace(type + " " + parameter.getNameAsString()));
        }
        return String.join(", ", values);
    }

    private static String joinNodes(Iterable<?> nodes) {
        List<String> values = new ArrayList<String>();
        for (Object node : nodes) {
            values.add(normalizeWhitespace(node.toString()));
        }
        return String.join(", ", values);
    }

    private static String modifiersToString(Iterable<?> modifiers) {
        List<String> values = new ArrayList<String>();
        for (Object modifier : modifiers) {
            String value = normalizeWhitespace(modifier.toString());
            if (!value.isEmpty()) {
                values.add(value);
            }
        }
        return String.join(" ", values);
    }

    private static String containingTypeName(Node node) {
        List<String> names = new ArrayList<String>();
        Optional<Node> current = node.getParentNode();
        while (current.isPresent()) {
            Node parent = current.get();
            if (parent instanceof TypeDeclaration<?>) {
                names.add(((TypeDeclaration<?>) parent).getNameAsString());
            }
            current = parent.getParentNode();
        }
        Collections.reverse(names);
        return String.join(".", names);
    }

    private static Expression unwrap(Expression expression) {
        Expression current = expression;
        while (true) {
            if (current instanceof EnclosedExpr) {
                current = ((EnclosedExpr) current).getInner();
                continue;
            }
            if (current instanceof CastExpr) {
                current = ((CastExpr) current).getExpression();
                continue;
            }
            return current;
        }
    }

    private static List<MethodCallExpr> methodCallChain(MethodCallExpr call) {
        List<MethodCallExpr> calls = new ArrayList<MethodCallExpr>();
        MethodCallExpr current = call;
        while (current != null) {
            calls.add(current);
            Optional<Expression> scope = current.getScope();
            if (scope.isPresent() && unwrap(scope.get()) instanceof MethodCallExpr) {
                current = (MethodCallExpr) unwrap(scope.get());
            } else {
                current = null;
            }
        }
        return calls;
    }

    private static String methodCallOwner(MethodCallExpr call) {
        if (!call.getScope().isPresent()) {
            return "";
        }
        Expression scope = unwrap(call.getScope().get());
        if (scope instanceof NameExpr) {
            return lastSegment(((NameExpr) scope).getNameAsString());
        }
        if (scope instanceof FieldAccessExpr) {
            return lastSegment(scope.toString());
        }
        return lastSegment(scope.toString());
    }

    private static boolean isToolTypeName(String typeName) {
        String simple = lastSegment(typeName);
        return TOOL_TYPES.contains(typeName) || TOOL_TYPES.contains(simple) || simple.endsWith("Tool");
    }

    private static boolean isSpecTypeName(String typeName) {
        String simple = lastSegment(typeName);
        return SPEC_TYPES.contains(typeName) ||
               SPEC_TYPES.contains(simple) ||
               simple.equals("SyncToolSpecification") ||
               simple.equals("AsyncToolSpecification");
    }

    private static String specKindFromType(String typeName) {
        String simple = lastSegment(typeName);
        if (simple.equals("AsyncToolSpecification")) {
            return "async";
        }
        if (simple.equals("SyncToolSpecification")) {
            return "sync";
        }
        return "";
    }

    private static String returnHintForSpecKind(String specKind) {
        if ("async".equals(specKind)) {
            return "Mono<CallToolResult>";
        }
        if ("sync".equals(specKind)) {
            return "CallToolResult";
        }
        return null;
    }

    private static boolean isLikelyToolBuilder(MethodCallExpr call) {
        for (MethodCallExpr item : methodCallChain(call)) {
            if (!item.getNameAsString().equals("builder")) {
                continue;
            }
            String owner = methodCallOwner(item);
            if (owner.equals("Tool") || owner.equals("McpTool") || owner.endsWith("Tool")) {
                return true;
            }
            if (item.getArguments().size() > 0 && owner.isEmpty()) {
                return true;
            }
        }
        return false;
    }

    private static String specKindFromBuilderChain(MethodCallExpr call) {
        for (MethodCallExpr item : methodCallChain(call)) {
            if (!item.getNameAsString().equals("builder")) {
                continue;
            }
            String owner = methodCallOwner(item);
            String kind = specKindFromType(owner);
            if (!kind.isEmpty()) {
                return kind;
            }
        }
        return "";
    }

    private static final class Options {
        private boolean checkDeps;
        private Path projectDir;
        private boolean includeTests;

        static Options parse(String[] args) {
            Options options = new Options();
            for (int index = 0; index < args.length; index++) {
                String arg = args[index];
                if ("--check-deps".equals(arg)) {
                    options.checkDeps = true;
                } else if ("--project-dir".equals(arg)) {
                    index++;
                    if (index >= args.length) {
                        throw new IllegalArgumentException("--project-dir requires a value");
                    }
                    options.projectDir = Paths.get(args[index]).toAbsolutePath().normalize();
                } else if ("--include-tests".equals(arg)) {
                    options.includeTests = true;
                } else {
                    throw new IllegalArgumentException("unknown argument: " + arg);
                }
            }
            return options;
        }

        void validate() {
            if (projectDir == null) {
                throw new IllegalArgumentException("--project-dir is required unless --check-deps is used");
            }
            if (!Files.isDirectory(projectDir)) {
                throw new IllegalArgumentException("--project-dir is not a directory: " + projectDir);
            }
        }
    }

    private interface StaticStringResolver {
        String resolve(Expression expression);
    }

    private static final class SourceFile {
        private final Path path;
        private final String relativePath;
        private final CompilationUnit unit;

        SourceFile(Path path, String relativePath, CompilationUnit unit) {
            this.path = path;
            this.relativePath = relativePath;
            this.unit = unit;
        }
    }

    private static final class Failure {
        private final String serverName;
        private final String language;
        private final String filePath;
        private final String stage;
        private final String errorType;
        private final String error;

        Failure(String serverName, String filePath, String stage, Exception ex) {
            this.serverName = serverName;
            this.language = LANGUAGE;
            this.filePath = filePath;
            this.stage = stage;
            this.errorType = ex.getClass().getSimpleName();
            this.error = ex.getMessage();
        }

        Map<String, Object> toMap() {
            Map<String, Object> map = new LinkedHashMap<String, Object>();
            map.put("server_name", serverName);
            map.put("language", language);
            map.put("file_path", filePath);
            map.put("stage", stage);
            map.put("error_type", errorType);
            map.put("error", error);
            return map;
        }
    }

    private static final class Stats {
        private int parsedFiles;
        private int javaFilesSeen;
        private int parseFailureCount;

        Map<String, Object> toMap() {
            Map<String, Object> map = new LinkedHashMap<String, Object>();
            map.put("parsed_files", parsedFiles);
            map.put("java_files_seen", javaFilesSeen);
            map.put("parse_failure_count", parseFailureCount);
            return map;
        }
    }

    private static final class MethodInfo {
        private final String name;
        private final String qualifiedName;
        private final String signature;
        private final String returnText;
        private final String filePath;
        private final String containingType;
        private final String doc;
        private final MethodDeclaration node;

        MethodInfo(String name, String qualifiedName, String signature, String returnText, String filePath, String containingType, String doc, MethodDeclaration node) {
            this.name = name;
            this.qualifiedName = qualifiedName;
            this.signature = signature;
            this.returnText = returnText;
            this.filePath = filePath;
            this.containingType = containingType;
            this.doc = doc;
            this.node = node;
        }
    }

    private static final class ToolMeta {
        private final String toolName;
        private final String description;
        private final Node node;
        private final String nameConfidence;

        ToolMeta(String toolName, String description, Node node) {
            this(toolName, description, node, "high");
        }

        ToolMeta(String toolName, String description, Node node, String nameConfidence) {
            this.toolName = toolName;
            this.description = description;
            this.node = node;
            this.nameConfidence = nameConfidence;
        }
    }

    private static final class HandlerInfo {
        private final String signature;
        private final String returnText;
        private final String filePath;
        private final Node node;
        private final String confidence;

        HandlerInfo(String signature, String returnText, String filePath, Node node, String confidence) {
            this.signature = signature;
            this.returnText = returnText;
            this.filePath = filePath;
            this.node = node;
            this.confidence = confidence;
        }
    }

    private static final class SpecInfo {
        private final ToolMeta tool;
        private final HandlerInfo handler;
        private final Node node;
        private final String specKind;
        private final String pattern;
        private final String confidence;

        SpecInfo(ToolMeta tool, HandlerInfo handler, Node node, String specKind, String pattern, String confidence) {
            this.tool = tool;
            this.handler = handler;
            this.node = node;
            this.specKind = specKind;
            this.pattern = pattern;
            this.confidence = confidence;
        }
    }

    private static final class ToolRecord {
        private final String serverName;
        private final String toolName;
        private final String description;
        private final String signature;
        private final String returnText;
        private final String language;
        private final String filePath;
        private final int line;
        private final int endLine;
        private final String pattern;
        private final String confidence;

        ToolRecord(String serverName, String toolName, String description, String signature, String returnText, String language, String filePath, int line, int endLine, String pattern, String confidence) {
            this.serverName = serverName;
            this.toolName = toolName;
            this.description = description;
            this.signature = signature;
            this.returnText = returnText;
            this.language = language;
            this.filePath = filePath;
            this.line = line;
            this.endLine = endLine;
            this.pattern = pattern;
            this.confidence = confidence;
        }

        Map<String, Object> toMap() {
            Map<String, Object> map = new LinkedHashMap<String, Object>();
            map.put("server_name", serverName);
            map.put("tool_name", toolName);
            map.put("description", description);
            map.put("signature", signature);
            map.put("return", returnText);
            map.put("language", language);
            map.put("file_path", filePath);
            map.put("line", line);
            map.put("end_line", endLine);
            map.put("pattern", pattern);
            map.put("confidence", confidence);
            return map;
        }
    }

    private static final class ProjectAnalyzer {
        private final Options options;
        private final Path root;
        private final String serverName;
        private final List<SourceFile> files = new ArrayList<SourceFile>();
        private final List<Failure> failures = new ArrayList<Failure>();
        private final Stats stats = new Stats();
        private final List<MethodInfo> methods = new ArrayList<MethodInfo>();
        private final Map<String, List<MethodInfo>> methodsByName = new HashMap<String, List<MethodInfo>>();
        private final Map<CompilationUnit, String> relativePathByUnit = new IdentityHashMap<CompilationUnit, String>();
        private final Map<String, List<String>> stringConstants = new HashMap<String, List<String>>();
        private final Map<String, ToolMeta> toolVariables = new HashMap<String, ToolMeta>();
        private final Map<String, SpecInfo> specVariables = new HashMap<String, SpecInfo>();
        private final Map<String, MethodInfo> dispatchHandlersByTool = new HashMap<String, MethodInfo>();
        private final String inferredToolPrefix;

        ProjectAnalyzer(Options options) {
            this.options = options;
            this.root = options.projectDir;
            this.serverName = root.getFileName() == null ? slashPath(root) : root.getFileName().toString();
            this.inferredToolPrefix = inferToolPrefix(this.serverName);
        }

        Map<String, Object> analyze() {
            loadFiles();
            indexMethodsAndConstants();
            indexToolVariables();
            indexSpecVariables();
            indexDispatchHandlers();

            List<ToolRecord> tools = new ArrayList<ToolRecord>();
            tools.addAll(extractAnnotationTools());
            tools.addAll(extractSpecBuilderTools());
            tools.addAll(extractSpecConstructorTools());
            tools.addAll(extractAddToolRegistrations());
            tools.addAll(extractToolCallRegistrations());
            tools.addAll(extractListToolsDispatchTools());

            int rawCount = tools.size();
            Map<String, Integer> rawPatternCounts = patternCounts(tools);
            List<ToolRecord> dedupedTools = deduplicateTools(tools);

            Map<String, Object> result = new LinkedHashMap<String, Object>();
            result.put("schema_version", 2);
            result.put("parser_backend", PARSER_BACKEND);
            result.put("server_name", serverName);
            result.put("project_path", slashPath(root));
            result.put("language", LANGUAGE);

            Map<String, Object> toolsByLanguage = new LinkedHashMap<String, Object>();
            List<Object> toolRows = new ArrayList<Object>();
            for (ToolRecord tool : dedupedTools) {
                toolRows.add(tool.toMap());
            }
            toolsByLanguage.put(LANGUAGE, toolRows);
            result.put("tools", toolsByLanguage);

            Map<String, Object> rawCounts = new LinkedHashMap<String, Object>();
            rawCounts.put(LANGUAGE, rawCount);
            result.put("raw_tool_counts", rawCounts);

            Map<String, Object> patternCounts = new LinkedHashMap<String, Object>();
            patternCounts.put(LANGUAGE, rawPatternCounts);
            result.put("pattern_counts_raw", patternCounts);

            Map<String, Object> statsByLanguage = new LinkedHashMap<String, Object>();
            statsByLanguage.put(LANGUAGE, stats.toMap());
            result.put("stats", statsByLanguage);

            List<Object> failureRows = new ArrayList<Object>();
            for (Failure failure : failures) {
                failureRows.add(failure.toMap());
            }
            result.put("failures", failureRows);
            result.put("pattern_names", PATTERN_NAMES);
            return result;
        }

        private void loadFiles() {
            ArrayDeque<Path> stack = new ArrayDeque<Path>();
            stack.push(root);
            while (!stack.isEmpty()) {
                Path current = stack.pop();
                List<Path> dirs = new ArrayList<Path>();
                List<Path> javaFiles = new ArrayList<Path>();
                try (DirectoryStream<Path> stream = Files.newDirectoryStream(current)) {
                    for (Path entry : stream) {
                        if (Files.isDirectory(entry)) {
                            dirs.add(entry);
                        } else if (Files.isRegularFile(entry) && entry.getFileName().toString().endsWith(".java")) {
                            javaFiles.add(entry);
                        }
                    }
                } catch (IOException ex) {
                    failures.add(new Failure(serverName, relativePath(root, current), "walk", ex));
                    continue;
                }

                dirs.sort(Comparator.comparing(path -> path.getFileName().toString().toLowerCase(Locale.ROOT)));
                Collections.reverse(dirs);
                for (Path dir : dirs) {
                    if (!shouldSkipDir(dir)) {
                        stack.push(dir);
                    }
                }

                javaFiles.sort(Comparator.comparing(path -> path.toString().toLowerCase(Locale.ROOT)));
                for (Path path : javaFiles) {
                    if (shouldSkipFile(path)) {
                        continue;
                    }
                    stats.javaFilesSeen++;
                    String rel = relativePath(root, path);
                    try {
                        CompilationUnit unit = StaticJavaParser.parse(path);
                        files.add(new SourceFile(path, rel, unit));
                        relativePathByUnit.put(unit, rel);
                        stats.parsedFiles++;
                    } catch (IOException | ParseProblemException ex) {
                        stats.parseFailureCount++;
                        failures.add(new Failure(serverName, rel, "parse", ex));
                    } catch (RuntimeException ex) {
                        stats.parseFailureCount++;
                        failures.add(new Failure(serverName, rel, "parse", ex));
                    }
                }
            }
        }

        private boolean shouldSkipDir(Path path) {
            String name = path.getFileName().toString();
            if (SKIP_DIRS.contains(name.toLowerCase(Locale.ROOT))) {
                return true;
            }
            if (options.includeTests) {
                return false;
            }
            return name.equalsIgnoreCase("test") ||
                   name.equalsIgnoreCase("tests") ||
                   name.equalsIgnoreCase("__tests__") ||
                   slashPath(path).toLowerCase(Locale.ROOT).contains("/src/test/");
        }

        private boolean shouldSkipFile(Path path) {
            if (options.includeTests) {
                return false;
            }
            String filename = path.getFileName().toString();
            return filename.endsWith("Test.java") ||
                   filename.endsWith("Tests.java") ||
                   filename.equals("package-info.java") ||
                   filename.equals("module-info.java");
        }

        private void indexMethodsAndConstants() {
            for (SourceFile file : files) {
                for (MethodDeclaration method : file.unit.findAll(MethodDeclaration.class)) {
                    String containingType = containingTypeName(method);
                    String qualified = containingType.isEmpty() ? method.getNameAsString() : containingType + "." + method.getNameAsString();
                    MethodInfo info = new MethodInfo(
                        method.getNameAsString(),
                        qualified,
                        methodSignature(method),
                        method.getType().toString(),
                        file.relativePath,
                        containingType,
                        javadocSummary(method),
                        method
                    );
                    methods.add(info);
                    if (!methodsByName.containsKey(info.name)) {
                        methodsByName.put(info.name, new ArrayList<MethodInfo>());
                    }
                    methodsByName.get(info.name).add(info);
                }

                for (FieldDeclaration field : file.unit.findAll(FieldDeclaration.class)) {
                    for (VariableDeclarator variable : field.getVariables()) {
                        if (!variable.getInitializer().isPresent()) {
                            continue;
                        }
                        String value = staticString(variable.getInitializer().get(), null);
                        if (value != null && !value.trim().isEmpty()) {
                            addStringConstant(variable.getNameAsString(), value);
                        }
                    }
                }
            }
        }

        private void addStringConstant(String name, String value) {
            if (!stringConstants.containsKey(name)) {
                stringConstants.put(name, new ArrayList<String>());
            }
            stringConstants.get(name).add(value);
        }

        private void indexToolVariables() {
            for (SourceFile file : files) {
                for (VariableDeclarator variable : file.unit.findAll(VariableDeclarator.class)) {
                    if (!variable.getInitializer().isPresent()) {
                        continue;
                    }
                    MethodInfo context = methodForNode(variable);
                    ToolMeta meta = extractToolMeta(variable.getInitializer().get(), context);
                    if (meta != null && meta.toolName != null && !meta.toolName.trim().isEmpty()) {
                        toolVariables.put(variable.getNameAsString(), meta);
                    }
                }
            }
        }

        private void indexSpecVariables() {
            for (SourceFile file : files) {
                for (VariableDeclarator variable : file.unit.findAll(VariableDeclarator.class)) {
                    if (!variable.getInitializer().isPresent()) {
                        continue;
                    }
                    SpecInfo spec = extractSpecInfo(variable.getInitializer().get());
                    if (spec != null && spec.tool != null && spec.tool.toolName != null && !spec.tool.toolName.trim().isEmpty()) {
                        specVariables.put(variable.getNameAsString(), spec);
                    }
                }
            }
        }

        private void indexDispatchHandlers() {
            for (SourceFile file : files) {
                for (SwitchStmt switchStmt : file.unit.findAll(SwitchStmt.class)) {
                    for (SwitchEntry entry : switchStmt.getEntries()) {
                        MethodInfo handler = resolveLikelyHandler(entry);
                        if (handler == null) {
                            continue;
                        }
                        for (Expression label : entry.getLabels()) {
                            String toolName = staticString(label, methodForNode(entry));
                            if (toolName != null && !toolName.trim().isEmpty()) {
                                dispatchHandlersByTool.putIfAbsent(toolName, handler);
                            }
                        }
                    }
                }

                for (SwitchExpr switchExpr : file.unit.findAll(SwitchExpr.class)) {
                    for (SwitchEntry entry : switchExpr.getEntries()) {
                        MethodInfo handler = resolveLikelyHandler(entry);
                        if (handler == null) {
                            continue;
                        }
                        for (Expression label : entry.getLabels()) {
                            String toolName = staticString(label, methodForNode(entry));
                            if (toolName != null && !toolName.trim().isEmpty()) {
                                dispatchHandlersByTool.putIfAbsent(toolName, handler);
                            }
                        }
                    }
                }

                for (IfStmt ifStmt : file.unit.findAll(IfStmt.class)) {
                    Set<String> names = extractToolNamesFromCondition(ifStmt.getCondition(), methodForNode(ifStmt));
                    if (names.isEmpty()) {
                        continue;
                    }
                    MethodInfo handler = resolveLikelyHandler(ifStmt.getThenStmt());
                    if (handler == null && ifStmt.getElseStmt().isPresent()) {
                        handler = resolveLikelyHandler(ifStmt.getElseStmt().get());
                    }
                    if (handler == null) {
                        continue;
                    }
                    for (String name : names) {
                        dispatchHandlersByTool.putIfAbsent(name, handler);
                    }
                }
            }
        }

        private List<ToolRecord> extractAnnotationTools() {
            List<ToolRecord> records = new ArrayList<ToolRecord>();
            for (MethodInfo method : methods) {
                Optional<AnnotationExpr> mcpTool = firstAnnotation(method.node, "McpTool");
                Optional<AnnotationExpr> springTool = firstAnnotation(method.node, "Tool");
                if (!mcpTool.isPresent() && !springTool.isPresent()) {
                    continue;
                }
                AnnotationExpr annotation = mcpTool.isPresent() ? mcpTool.get() : springTool.get();
                String toolName = annotationNamedString(annotation, NAME_KEYS, expression -> staticString(expression, method));
                if (toolName == null) {
                    toolName = annotationSingleMemberString(annotation, expression -> staticString(expression, method));
                }
                if (toolName == null || toolName.trim().isEmpty()) {
                    toolName = method.name;
                }
                String description = annotationNamedString(annotation, DESCRIPTION_KEYS, expression -> staticString(expression, method));
                if (description == null || description.trim().isEmpty()) {
                    description = method.doc;
                }
                String pattern = mcpTool.isPresent() ? "java_mcp_tool_annotation" : "java_spring_tool_annotation";
                String confidence = mcpTool.isPresent() ? "high" : "medium";
                records.add(makeRecord(toolName, description, method.signature, method.returnText, method.filePath, method.node, pattern, confidence));
            }
            return records;
        }

        private List<ToolRecord> extractSpecBuilderTools() {
            List<ToolRecord> records = new ArrayList<ToolRecord>();
            for (SourceFile file : files) {
                for (MethodCallExpr call : file.unit.findAll(MethodCallExpr.class)) {
                    SpecInfo spec = extractSpecInfoFromBuilder(call);
                    if (spec == null || spec.tool == null || spec.tool.toolName == null || spec.tool.toolName.trim().isEmpty()) {
                        continue;
                    }
                    records.add(recordFromSpec(spec, spec.pattern, spec.confidence));
                }
            }
            return records;
        }

        private List<ToolRecord> extractSpecConstructorTools() {
            List<ToolRecord> records = new ArrayList<ToolRecord>();
            for (SourceFile file : files) {
                for (ObjectCreationExpr creation : file.unit.findAll(ObjectCreationExpr.class)) {
                    SpecInfo spec = extractSpecInfoFromConstructor(creation);
                    if (spec == null || spec.tool == null || spec.tool.toolName == null || spec.tool.toolName.trim().isEmpty()) {
                        continue;
                    }
                    records.add(recordFromSpec(spec, "java_tool_spec_constructor", spec.confidence));
                }
            }
            return records;
        }

        private List<ToolRecord> extractAddToolRegistrations() {
            List<ToolRecord> records = new ArrayList<ToolRecord>();
            for (SourceFile file : files) {
                for (MethodCallExpr call : file.unit.findAll(MethodCallExpr.class)) {
                    String name = call.getNameAsString();
                    if (!name.equals("addTool") && !name.equals("tools") && !name.equals("tool")) {
                        continue;
                    }
                    String pattern = name.equals("tool")
                        ? "java_tool_method_registration"
                        : "java_add_tool_registration";
                    for (int argumentIndex = 0; argumentIndex < call.getArguments().size(); argumentIndex++) {
                        Expression arg = call.getArgument(argumentIndex);
                        SpecInfo spec = extractSpecInfo(arg);
                        if (spec != null && spec.tool != null && spec.tool.toolName != null && !spec.tool.toolName.trim().isEmpty()) {
                            HandlerInfo handler = argumentIndex + 1 < call.getArguments().size()
                                ? resolveHandler(call.getArgument(argumentIndex + 1), spec.specKind)
                                : null;
                            if (handler == null) {
                                records.add(recordFromSpec(spec, pattern, "high"));
                            } else {
                                records.add(makeRecord(
                                    spec.tool.toolName,
                                    spec.tool.description,
                                    handler.signature,
                                    handler.returnText,
                                    handler.filePath,
                                    handler.node,
                                    pattern,
                                    handler.confidence
                                ));
                            }
                            continue;
                        }
                        ToolMeta meta = extractToolMeta(arg, methodForNode(call));
                        if (meta != null && meta.toolName != null && !meta.toolName.trim().isEmpty()) {
                            HandlerInfo handler = argumentIndex + 1 < call.getArguments().size()
                                ? resolveHandler(call.getArgument(argumentIndex + 1), "sync")
                                : null;
                            records.add(makeRecord(
                                meta.toolName,
                                meta.description,
                                handler == null ? null : handler.signature,
                                handler == null ? null : handler.returnText,
                                handler == null ? relPathFor(call) : handler.filePath,
                                handler == null ? call : handler.node,
                                pattern,
                                "low".equals(meta.nameConfidence)
                                    ? "low"
                                    : (handler == null ? "low" : handler.confidence)
                            ));
                        }
                    }
                }
            }
            return records;
        }

        private List<ToolRecord> extractToolCallRegistrations() {
            List<ToolRecord> records = new ArrayList<ToolRecord>();
            for (SourceFile file : files) {
                for (MethodCallExpr call : file.unit.findAll(MethodCallExpr.class)) {
                    if (!call.getNameAsString().equals("toolCall")) {
                        continue;
                    }
                    if (call.getArguments().isEmpty()) {
                        continue;
                    }
                    MethodInfo context = methodForNode(call);
                    ToolMeta meta = extractToolMeta(call.getArgument(0), context);
                    if (meta == null || meta.toolName == null || meta.toolName.trim().isEmpty()) {
                        meta = toolMetaFromNameAndDescriptionChain(call, context);
                    }
                    if (meta == null || meta.toolName == null || meta.toolName.trim().isEmpty()) {
                        continue;
                    }
                    HandlerInfo handler = null;
                    if (call.getArguments().size() > 1) {
                        handler = resolveHandler(call.getArgument(1), "sync");
                    }
                    records.add(makeRecord(
                        meta.toolName,
                        meta.description,
                        handler == null ? null : handler.signature,
                        handler == null ? "CallToolResult" : handler.returnText,
                        handler == null ? relPathFor(call) : handler.filePath,
                        handler == null ? call : handler.node,
                        "java_tool_call_registration",
                        handler == null ? "medium" : "high"
                    ));
                }
            }
            return records;
        }

        private List<ToolRecord> extractListToolsDispatchTools() {
            List<ToolRecord> records = new ArrayList<ToolRecord>();
            Set<Node> seenNodes = Collections.newSetFromMap(new IdentityHashMap<Node, Boolean>());
            for (SourceFile file : files) {
                for (MethodCallExpr call : file.unit.findAll(MethodCallExpr.class)) {
                    if (!isInsideListToolsContext(call) || !isLikelyToolBuilder(call)) {
                        continue;
                    }
                    ToolMeta meta = extractToolMeta(call, methodForNode(call));
                    if (meta == null || meta.toolName == null || meta.toolName.trim().isEmpty() || !seenNodes.add(meta.node)) {
                        continue;
                    }
                    MethodInfo handler = dispatchHandlersByTool.get(meta.toolName);
                    records.add(makeRecord(
                        meta.toolName,
                        meta.description,
                        handler == null ? null : handler.signature,
                        handler == null ? null : handler.returnText,
                        handler == null ? relPathFor(meta.node) : handler.filePath,
                        handler == null ? meta.node : handler.node,
                        "java_list_tools_dispatch",
                        handler == null ? "low" : "medium"
                    ));
                }
                for (ObjectCreationExpr creation : file.unit.findAll(ObjectCreationExpr.class)) {
                    if (!isInsideListToolsContext(creation) || !isToolTypeName(creation.getType().toString())) {
                        continue;
                    }
                    ToolMeta meta = extractToolMeta(creation, methodForNode(creation));
                    if (meta == null || meta.toolName == null || meta.toolName.trim().isEmpty() || !seenNodes.add(meta.node)) {
                        continue;
                    }
                    MethodInfo handler = dispatchHandlersByTool.get(meta.toolName);
                    records.add(makeRecord(
                        meta.toolName,
                        meta.description,
                        handler == null ? null : handler.signature,
                        handler == null ? null : handler.returnText,
                        handler == null ? relPathFor(meta.node) : handler.filePath,
                        handler == null ? meta.node : handler.node,
                        "java_list_tools_dispatch",
                        handler == null ? "low" : "medium"
                    ));
                }
            }
            return records;
        }

        private SpecInfo extractSpecInfo(Expression expression) {
            Expression expr = unwrap(expression);
            if (expr instanceof NameExpr) {
                return specVariables.get(((NameExpr) expr).getNameAsString());
            }
            if (expr instanceof FieldAccessExpr) {
                return specVariables.get(((FieldAccessExpr) expr).getNameAsString());
            }
            if (expr instanceof MethodCallExpr) {
                return extractSpecInfoFromBuilder((MethodCallExpr) expr);
            }
            if (expr instanceof ObjectCreationExpr) {
                return extractSpecInfoFromConstructor((ObjectCreationExpr) expr);
            }
            return null;
        }

        private SpecInfo extractSpecInfoFromBuilder(MethodCallExpr call) {
            String specKind = specKindFromBuilderChain(call);
            if (specKind.isEmpty()) {
                return null;
            }
            List<MethodCallExpr> chain = methodCallChain(call);
            MethodInfo context = methodForNode(call);
            ToolMeta tool = null;
            HandlerInfo handler = null;
            for (MethodCallExpr item : chain) {
                String name = item.getNameAsString();
                if ((name.equals("tool") || name.equals("withTool")) && !item.getArguments().isEmpty()) {
                    tool = extractToolMeta(item.getArgument(0), context);
                }
                if ((name.equals("callHandler") || name.equals("handler") || name.equals("withCallHandler") || name.equals("callToolHandler")) && !item.getArguments().isEmpty()) {
                    handler = resolveHandler(item.getArgument(0), specKind);
                }
            }
            if (tool == null) {
                tool = toolMetaFromNameAndDescriptionChain(call, context);
            }
            if (tool == null) {
                return null;
            }
            String pattern = "async".equals(specKind) ? "java_async_tool_spec_builder" : "java_sync_tool_spec_builder";
            return new SpecInfo(tool, handler, call, specKind, pattern, handler == null ? "medium" : "high");
        }

        private SpecInfo extractSpecInfoFromConstructor(ObjectCreationExpr creation) {
            String specKind = specKindFromType(creation.getType().toString());
            if (specKind.isEmpty() && !isSpecTypeName(creation.getType().toString())) {
                return null;
            }
            if (specKind.isEmpty()) {
                specKind = "sync";
            }
            if (creation.getArguments().isEmpty()) {
                return null;
            }
            MethodInfo context = methodForNode(creation);
            ToolMeta tool = extractToolMeta(creation.getArgument(0), context);
            if (tool == null) {
                return null;
            }
            HandlerInfo handler = null;
            for (int index = 1; index < creation.getArguments().size(); index++) {
                handler = resolveHandler(creation.getArgument(index), specKind);
                if (handler != null) {
                    break;
                }
            }
            return new SpecInfo(tool, handler, creation, specKind, "java_tool_spec_constructor", handler == null ? "medium" : "high");
        }

        private ToolMeta extractToolMeta(Expression expression, MethodInfo context) {
            Expression expr = unwrap(expression);
            if (expr instanceof NameExpr) {
                return toolVariables.get(((NameExpr) expr).getNameAsString());
            }
            if (expr instanceof FieldAccessExpr) {
                return toolVariables.get(((FieldAccessExpr) expr).getNameAsString());
            }
            if (expr instanceof MethodCallExpr) {
                return extractToolMetaFromBuilder((MethodCallExpr) expr, context);
            }
            if (expr instanceof ObjectCreationExpr) {
                return extractToolMetaFromConstructor((ObjectCreationExpr) expr, context);
            }
            return null;
        }

        private ToolMeta extractToolMetaFromBuilder(MethodCallExpr call, MethodInfo context) {
            if (!isLikelyToolBuilder(call)) {
                return null;
            }
            List<MethodCallExpr> chain = methodCallChain(call);
            String toolName = null;
            String description = null;
            Node node = call;
            for (MethodCallExpr item : chain) {
                String name = item.getNameAsString();
                if (name.equals("builder") && !item.getArguments().isEmpty()) {
                    toolName = staticString(item.getArgument(0), context);
                    if (toolName == null) {
                        toolName = inferredToolName(item.getArgument(0), context);
                    }
                    node = item;
                } else if ((name.equals("name") || name.equals("withName")) && !item.getArguments().isEmpty()) {
                    toolName = staticString(item.getArgument(0), context);
                    if (toolName == null) {
                        toolName = inferredToolName(item.getArgument(0), context);
                    }
                } else if ((name.equals("description") || name.equals("withDescription")) && !item.getArguments().isEmpty()) {
                    description = staticString(item.getArgument(0), context);
                }
            }
            if (toolName == null || toolName.trim().isEmpty()) {
                return null;
            }
            return new ToolMeta(toolName, description, node);
        }

        private ToolMeta extractToolMetaFromConstructor(ObjectCreationExpr creation, MethodInfo context) {
            String typeName = creation.getType().toString();
            if (!isToolTypeName(typeName)) {
                return null;
            }
            String toolName = null;
            String description = null;
            if (creation.getArguments().size() > 0) {
                toolName = staticString(creation.getArgument(0), context);
                if (toolName == null) {
                    toolName = inferredToolName(creation.getArgument(0), context);
                }
            }
            if (creation.getArguments().size() > 1) {
                description = staticString(creation.getArgument(1), context);
                if (description == null) {
                    description = partiallyStaticString(creation.getArgument(1), context);
                }
            }
            if (toolName == null || toolName.trim().isEmpty()) {
                return null;
            }
            return new ToolMeta(
                toolName,
                description,
                creation,
                staticString(creation.getArgument(0), context) == null ? "low" : "high"
            );
        }

        private ToolMeta toolMetaFromNameAndDescriptionChain(MethodCallExpr call, MethodInfo context) {
            List<MethodCallExpr> chain = methodCallChain(call);
            String toolName = null;
            String description = null;
            for (MethodCallExpr item : chain) {
                String name = item.getNameAsString();
                if ((name.equals("name") || name.equals("toolName") || name.equals("withName")) && !item.getArguments().isEmpty()) {
                    toolName = staticString(item.getArgument(0), context);
                } else if ((name.equals("description") || name.equals("withDescription")) && !item.getArguments().isEmpty()) {
                    description = staticString(item.getArgument(0), context);
                }
            }
            if (toolName == null || toolName.trim().isEmpty()) {
                return null;
            }
            return new ToolMeta(toolName, description, call);
        }

        private HandlerInfo resolveHandler(Expression expression, String specKind) {
            Expression expr = unwrap(expression);
            if (expr instanceof MethodReferenceExpr) {
                MethodReferenceExpr reference = (MethodReferenceExpr) expr;
                MethodInfo method = resolveMethodReference(reference);
                if (method != null) {
                    return handlerFromMethod(method, "high");
                }
            }
            if (expr instanceof LambdaExpr) {
                LambdaExpr lambda = (LambdaExpr) expr;
                MethodInfo handler = resolveLikelyHandler(lambda.getBody());
                if (handler != null) {
                    return handlerFromMethod(handler, "high");
                }
                return new HandlerInfo(lambdaSignature(lambda), returnHintForSpecKind(specKind), relPathFor(lambda), lambda, "medium");
            }
            if (expr instanceof ObjectCreationExpr) {
                for (MethodDeclaration method : ((ObjectCreationExpr) expr).findAll(MethodDeclaration.class)) {
                    if (method.getNameAsString().equals("apply") ||
                        method.getNameAsString().equals("call") ||
                        method.getNameAsString().equals("handle") ||
                        method.getNameAsString().equals("execute")) {
                        MethodInfo info = methodInfoFor(method);
                        if (info != null) {
                            return handlerFromMethod(info, "medium");
                        }
                    }
                }
            }
            if (expr instanceof MethodCallExpr) {
                MethodInfo method = uniqueMethodByName(((MethodCallExpr) expr).getNameAsString());
                if (method != null) {
                    return handlerFromMethod(method, "medium");
                }
            }
            return null;
        }

        private MethodInfo resolveMethodReference(MethodReferenceExpr reference) {
            String identifier = reference.getIdentifier();
            List<MethodInfo> candidates = methodsByName.get(identifier);
            if (candidates == null || candidates.isEmpty()) {
                return null;
            }

            MethodInfo referenceContext = methodForNode(reference);
            if (referenceContext != null && referenceContext.containingType != null) {
                List<MethodInfo> sameType = new ArrayList<MethodInfo>();
                for (MethodInfo candidate : candidates) {
                    if (referenceContext.containingType.equals(candidate.containingType)) {
                        sameType.add(candidate);
                    }
                }
                if (sameType.size() == 1) {
                    return sameType.get(0);
                }
            }

            if (candidates.size() == 1) {
                return candidates.get(0);
            }
            return null;
        }

        private HandlerInfo handlerFromMethod(MethodInfo method, String confidence) {
            return new HandlerInfo(method.signature, method.returnText, method.filePath, method.node, confidence);
        }

        private String lambdaSignature(LambdaExpr lambda) {
            List<String> params = new ArrayList<String>();
            for (Parameter parameter : lambda.getParameters()) {
                if (parameter.getType().isUnknownType()) {
                    params.add(parameter.getNameAsString());
                } else {
                    params.add(parameter.getType() + " " + parameter.getNameAsString());
                }
            }
            return "lambda (" + String.join(", ", params) + ")";
        }

        private MethodInfo resolveLikelyHandler(Node node) {
            for (MethodCallExpr call : node.findAll(MethodCallExpr.class)) {
                String name = call.getNameAsString();
                if (IGNORED_INVOCATION_NAMES.contains(name)) {
                    continue;
                }
                MethodInfo method = uniqueMethodByName(name);
                if (method != null) {
                    return method;
                }
            }
            return null;
        }

        private Set<String> extractToolNamesFromCondition(Expression condition, MethodInfo context) {
            Set<String> names = new LinkedHashSet<String>();
            for (StringLiteralExpr literal : condition.findAll(StringLiteralExpr.class)) {
                if (isToolNameCondition(condition)) {
                    names.add(literal.getValue());
                }
            }
            return names;
        }

        private boolean isToolNameCondition(Expression condition) {
            String lower = condition.toString().toLowerCase(Locale.ROOT);
            return lower.contains("name") || lower.contains("tool");
        }

        @SuppressWarnings("unchecked")
        private boolean isInsideListToolsContext(Node node) {
            Optional<MethodDeclaration> method = node.findAncestor(MethodDeclaration.class);
            if (method.isPresent()) {
                MethodDeclaration value = method.get();
                String name = value.getNameAsString().toLowerCase(Locale.ROOT);
                String returnType = value.getType().toString().toLowerCase(Locale.ROOT);
                if (name.contains("listtools") || returnType.contains("listtoolsresult")) {
                    return true;
                }
            }
            Optional<Node> current = node.getParentNode();
            while (current.isPresent()) {
                Node parent = current.get();
                if (parent instanceof ObjectCreationExpr) {
                    String typeName = ((ObjectCreationExpr) parent).getType().toString().toLowerCase(Locale.ROOT);
                    if (typeName.contains("listtoolsresult")) {
                        return true;
                    }
                }
                if (parent instanceof MethodCallExpr) {
                    String name = ((MethodCallExpr) parent).getNameAsString().toLowerCase(Locale.ROOT);
                    if (name.contains("listtools") || name.equals("withlisttoolshandler")) {
                        return true;
                    }
                }
                current = parent.getParentNode();
            }
            return false;
        }

        private MethodInfo uniqueMethodByName(String name) {
            List<MethodInfo> values = methodsByName.get(name);
            if (values == null || values.isEmpty()) {
                return null;
            }
            if (values.size() == 1) {
                return values.get(0);
            }
            return null;
        }

        private MethodInfo methodInfoFor(MethodDeclaration method) {
            for (MethodInfo info : methods) {
                if (info.node == method) {
                    return info;
                }
            }
            return null;
        }

        @SuppressWarnings("unchecked")
        private MethodInfo methodForNode(Node node) {
            Optional<MethodDeclaration> method = node.findAncestor(MethodDeclaration.class);
            return method.map(this::methodInfoFor).orElse(null);
        }

        private String relPathFor(Node node) {
            Optional<CompilationUnit> unit = node.findCompilationUnit();
            if (unit.isPresent() && relativePathByUnit.containsKey(unit.get())) {
                return relativePathByUnit.get(unit.get());
            }
            return "";
        }

        private String inferredToolName(Expression expression, MethodInfo context) {
            if (inferredToolPrefix == null || expression == null) {
                return null;
            }
            Expression expr = unwrap(expression);
            if (!(expr instanceof BinaryExpr)) {
                return null;
            }
            BinaryExpr binary = (BinaryExpr) expr;
            if (binary.getOperator() != BinaryExpr.Operator.PLUS) {
                return null;
            }
            String left = staticString(binary.getLeft(), context);
            String right = staticString(binary.getRight(), context);
            boolean leftIsPrefix = isPrefixExpression(binary.getLeft());
            boolean rightIsPrefix = isPrefixExpression(binary.getRight());
            if (leftIsPrefix && right != null) {
                return inferredToolPrefix + right;
            }
            if (left != null && rightIsPrefix) {
                return left + inferredToolPrefix;
            }
            return null;
        }

        private boolean isPrefixExpression(Expression expression) {
            if (expression == null) {
                return false;
            }
            String text = expression.toString().toLowerCase(Locale.ROOT);
            return text.equals("prefix") ||
                   text.endsWith(".prefix") ||
                   text.contains("getprefix(");
        }

        private String partiallyStaticString(Expression expression, MethodInfo context) {
            if (expression == null) {
                return null;
            }
            String exact = staticString(expression, context);
            if (exact != null) {
                return exact;
            }
            Expression expr = unwrap(expression);
            if (expr instanceof BinaryExpr) {
                BinaryExpr binary = (BinaryExpr) expr;
                if (binary.getOperator() != BinaryExpr.Operator.PLUS) {
                    return null;
                }
                String left = partiallyStaticString(binary.getLeft(), context);
                String right = partiallyStaticString(binary.getRight(), context);
                if (left == null || right == null) {
                    return null;
                }
                return left + right;
            }
            if (expr instanceof StringLiteralExpr || expr instanceof TextBlockLiteralExpr) {
                return staticString(expr, context);
            }
            if (expr instanceof NameExpr ||
                expr instanceof FieldAccessExpr ||
                expr instanceof MethodCallExpr) {
                return "<dynamic>";
            }
            return null;
        }

        private String staticString(Expression expression, MethodInfo context) {
            if (expression == null) {
                return null;
            }
            return staticString(expression, context, new HashSet<String>());
        }

        private String staticString(Expression expression, MethodInfo context, Set<String> seen) {
            Expression expr = unwrap(expression);
            if (expr instanceof StringLiteralExpr) {
                return ((StringLiteralExpr) expr).getValue();
            }
            if (expr instanceof TextBlockLiteralExpr) {
                return ((TextBlockLiteralExpr) expr).getValue();
            }
            if (expr instanceof BinaryExpr) {
                BinaryExpr binary = (BinaryExpr) expr;
                if (binary.getOperator() == BinaryExpr.Operator.PLUS) {
                    String left = staticString(binary.getLeft(), context, seen);
                    String right = staticString(binary.getRight(), context, seen);
                    return left != null && right != null ? left + right : null;
                }
            }
            if (expr instanceof NameExpr) {
                return staticStringIdentifier(((NameExpr) expr).getNameAsString(), context, lineOf(expr), seen);
            }
            if (expr instanceof FieldAccessExpr) {
                return staticStringIdentifier(((FieldAccessExpr) expr).getNameAsString(), context, lineOf(expr), seen);
            }
            if (expr instanceof MethodCallExpr) {
                MethodCallExpr call = (MethodCallExpr) expr;
                if (call.getNameAsString().equals("concat") && call.getScope().isPresent()) {
                    String left = staticString(call.getScope().get(), context, seen);
                    String right = call.getArguments().isEmpty() ? null : staticString(call.getArgument(0), context, seen);
                    return left != null && right != null ? left + right : null;
                }
            }
            if (expr instanceof ConditionalExpr) {
                ConditionalExpr conditional = (ConditionalExpr) expr;
                String thenValue = staticString(conditional.getThenExpr(), context, seen);
                String elseValue = staticString(conditional.getElseExpr(), context, seen);
                return thenValue != null && thenValue.equals(elseValue) ? thenValue : null;
            }
            return null;
        }

        private String staticStringIdentifier(String identifier, MethodInfo context, int line, Set<String> seen) {
            if (!seen.add(identifier)) {
                return null;
            }
            if (context != null) {
                String local = staticLocalString(identifier, context, line, seen);
                if (local != null && !local.trim().isEmpty()) {
                    return local;
                }
            }
            List<String> values = stringConstants.get(identifier);
            if (values != null && !values.isEmpty()) {
                Set<String> distinct = new LinkedHashSet<String>(values);
                if (distinct.size() == 1) {
                    return values.get(0);
                }
            }
            return null;
        }

        private String staticLocalString(String identifier, MethodInfo context, int beforeLine, Set<String> seen) {
            for (VariableDeclarator variable : context.node.findAll(VariableDeclarator.class)) {
                if (!variable.getNameAsString().equals(identifier) || !variable.getInitializer().isPresent()) {
                    continue;
                }
                if (lineOf(variable) > beforeLine) {
                    continue;
                }
                String value = staticString(variable.getInitializer().get(), context, seen);
                if (value != null && !value.trim().isEmpty()) {
                    return value;
                }
            }
            return null;
        }

        private ToolRecord recordFromSpec(SpecInfo spec, String pattern, String confidence) {
            HandlerInfo handler = spec.handler;
            String signature = handler == null ? null : handler.signature;
            String returnText = handler == null ? returnHintForSpecKind(spec.specKind) : handler.returnText;
            String filePath = handler == null ? relPathFor(spec.node) : handler.filePath;
            Node node = handler == null ? spec.node : handler.node;
            String effectiveConfidence = handler == null ? confidence : handler.confidence;
            return makeRecord(spec.tool.toolName, spec.tool.description, signature, returnText, filePath, node, pattern, effectiveConfidence);
        }

        private ToolRecord makeRecord(String toolName, String description, String signature, String returnText, String filePath, Node node, String pattern, String confidence) {
            return new ToolRecord(
                serverName,
                toolName,
                description,
                signature,
                returnText,
                LANGUAGE,
                filePath,
                lineOf(node),
                endLineOf(node),
                pattern,
                confidence
            );
        }

        private Map<String, Integer> patternCounts(List<ToolRecord> tools) {
            Map<String, Integer> result = new LinkedHashMap<String, Integer>();
            for (String pattern : PATTERN_NAMES) {
                result.put(pattern, 0);
            }
            for (ToolRecord tool : tools) {
                result.put(tool.pattern, result.containsKey(tool.pattern) ? result.get(tool.pattern) + 1 : 1);
            }
            return result;
        }

        private List<ToolRecord> deduplicateTools(List<ToolRecord> tools) {
            Map<String, ToolRecord> selected = new LinkedHashMap<String, ToolRecord>();
            for (ToolRecord tool : tools) {
                if (tool.toolName == null || tool.toolName.trim().isEmpty()) {
                    continue;
                }
                String key = serverName + "::" + tool.toolName;
                if (!selected.containsKey(key) || toolScore(tool) > toolScore(selected.get(key))) {
                    selected.put(key, tool);
                }
            }
            List<ToolRecord> result = new ArrayList<ToolRecord>(selected.values());
            result.sort(
                Comparator.comparing((ToolRecord tool) -> tool.filePath == null ? "" : tool.filePath, String.CASE_INSENSITIVE_ORDER)
                    .thenComparingInt(tool -> tool.line)
                    .thenComparing(tool -> tool.toolName == null ? "" : tool.toolName)
            );
            return result;
        }

        private int toolScore(ToolRecord tool) {
            int score = 0;
            if ("high".equals(tool.confidence)) {
                score += 300;
            } else if ("medium".equals(tool.confidence)) {
                score += 200;
            } else if ("low".equals(tool.confidence)) {
                score += 100;
            }
            if (tool.description != null && !tool.description.trim().isEmpty()) {
                score += 20;
            }
            if (tool.signature != null && !tool.signature.trim().isEmpty()) {
                score += 10;
            }
            if (tool.returnText != null && !tool.returnText.trim().isEmpty()) {
                score += 5;
            }
            if ("java_mcp_tool_annotation".equals(tool.pattern)) {
                score += 8;
            } else if ("java_spring_tool_annotation".equals(tool.pattern)) {
                score += 6;
            } else if ("java_tool_call_registration".equals(tool.pattern) || "java_add_tool_registration".equals(tool.pattern)) {
                score += 4;
            }
            return score;
        }
    }

    private static final class Json {
        private Json() {
        }

        static String write(Object value) {
            StringBuilder builder = new StringBuilder();
            append(builder, value);
            return builder.toString();
        }

        @SuppressWarnings("unchecked")
        private static void append(StringBuilder builder, Object value) {
            if (value == null) {
                builder.append("null");
            } else if (value instanceof String) {
                appendString(builder, (String) value);
            } else if (value instanceof Number || value instanceof Boolean) {
                builder.append(value.toString());
            } else if (value instanceof Map<?, ?>) {
                builder.append('{');
                boolean first = true;
                for (Map.Entry<?, ?> entry : ((Map<?, ?>) value).entrySet()) {
                    if (!first) {
                        builder.append(',');
                    }
                    first = false;
                    appendString(builder, String.valueOf(entry.getKey()));
                    builder.append(':');
                    append(builder, entry.getValue());
                }
                builder.append('}');
            } else if (value instanceof Iterable<?>) {
                builder.append('[');
                boolean first = true;
                for (Object item : (Iterable<?>) value) {
                    if (!first) {
                        builder.append(',');
                    }
                    first = false;
                    append(builder, item);
                }
                builder.append(']');
            } else {
                appendString(builder, value.toString());
            }
        }

        private static void appendString(StringBuilder builder, String value) {
            builder.append('"');
            for (int index = 0; index < value.length(); index++) {
                char ch = value.charAt(index);
                switch (ch) {
                    case '"':
                        builder.append("\\\"");
                        break;
                    case '\\':
                        builder.append("\\\\");
                        break;
                    case '\b':
                        builder.append("\\b");
                        break;
                    case '\f':
                        builder.append("\\f");
                        break;
                    case '\n':
                        builder.append("\\n");
                        break;
                    case '\r':
                        builder.append("\\r");
                        break;
                    case '\t':
                        builder.append("\\t");
                        break;
                    default:
                        if (ch < 0x20) {
                            builder.append(String.format("\\u%04x", (int) ch));
                        } else {
                            builder.append(ch);
                        }
                        break;
                }
            }
            builder.append('"');
        }
    }
}
