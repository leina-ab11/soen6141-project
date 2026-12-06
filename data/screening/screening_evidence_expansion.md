# Screening evidence

21 candidates from `data/screening/screening_queue.csv`.

The suggestion below is **not the decision**. Each entry shows the
project's own changelog wording, whether docs changed, and the linked
issue. Read those, then record YOUR verdict in the screening sheet.

Rule used: a project that keeps a changelog has already classified its
own changes. "Fix X" and "X no longer Y" describe a defect. "Add X"
and "X now does Y" describe a change. Where the changelog is silent or
ambiguous, the entry is marked UNDECIDED and needs reading.

---

### 1. NLog/NLog#6380 — suggestion: **keep** (no decisive signal)

**ConditionParser - Support integer literals outside Int32 range**

evidence:
- no in-repo changelog in this project — the diff and the issue below are the evidence

`31+/2-` across 1 source file(s)

tests added — in these repos the names read as sentences, so they say what the author thought they were doing:

- `RelationalOperatorOutsideInt32RangeTest`
- `NumberOutsideInt32RangeTest`

the change to the source:

`src/NLog/Conditions/ConditionParser.cs`

```diff
@@ -317,8 +317,14 @@ private ConditionExpression ParseNumber(bool negative)
                 return new ConditionLiteralExpression(negative ? -d : d);
             }
 
-            var i = int.Parse(numberString, CultureInfo.InvariantCulture);
-            return new ConditionLiteralExpression(negative ? -i : i);
+            var l = long.Parse(negative ? "-" + numberString : numberString, NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture);
+
+            if (l >= int.MinValue && l <= int.MaxValue)
+            {
+                return new ConditionLiteralExpression((int)l);
+            }
+
+            return new ConditionLiteralExpression(l);
         }
 
         private ConditionExpression ParseBooleanRelation()

```

https://github.com/NLog/NLog/pull/6380

my verdict: keep    reason: condition literals threw OverflowException at parse time, including -2147483648 which is inside Int32 range; comparisons already promoted to long while literal parsing did not - wrong behaviour

---

### 2. fluentassertions/fluentassertions#3354 — suggestion: **keep** (evidence is mixed — read the diff)

**JsonNodeAssertions.BeNumeric/NotBeNumeric no longer throw on manually constructed JsonNode**

evidence:
- no in-repo changelog in this project — the diff and the issue below are the evidence
- title reads as a fix: "JsonNodeAssertions.BeNumeric/NotBeNumeric no longer throw on manually "
- documentation changed (1 file(s)) — neutral in these repos, the docs cover configuration

`53+/1-` across 1 source file(s), 1 doc file(s)

tests added — in these repos the names read as sentences, so they say what the author thought they were doing:

- `A_manually_constructed_numeric_value_is_numeric`
- `A_manually_constructed_numeric_value_can_return_the_actual_value`
- `A_manually_constructed_non_numeric_value_is_not_numeric`

the change to the source:

`Src/FluentAssertions/Specialized/JsonValueExtensions.cs`

```diff
@@ -11,7 +11,22 @@ internal static class JsonValueExtensions
 {
     public static bool IsNumeric(this JsonValue value)
     {
-        return value.GetValue<JsonElement>().ValueKind == JsonValueKind.Number;
+#if NET8_0_OR_GREATER
+        return value.GetValueKind() == JsonValueKind.Number;
+#else
+        return GetJsonElement(value).ValueKind == JsonValueKind.Number;
+
+        static JsonElement GetJsonElement(JsonValue value)
+        {
+            if (value.TryGetValue(out JsonElement element))
+            {
+                return element;
+            }
+
+            // Manually constructed JsonNode value, does not have an underlying JsonElement
+            return JsonSerializer.SerializeToElement(value);
+        }
+#endif
     }
 }

```

https://github.com/fluentassertions/fluentassertions/pull/3354

my verdict: keep    reason: marked as a bug and it fixes manually constructed jsonNode

---

### 3. jbogard/MediatR#1197 — suggestion: **keep** (clear)

**Let 0 disable the generic registration and timeout limits**

evidence:
- no in-repo changelog in this project — the diff and the issue below are the evidence
- documentation changed (1 file(s)) — neutral in these repos, the docs cover configuration
- linked issue #1196: "Setting generic registration limits to 0 doesn't disable them"
-   the reporter describes something behaving wrongly (weight 2 - written before any fix existed)

`76+/4-` across 1 source file(s), 1 doc file(s)

**the reporter wrote** (issue #1196):

> The XML docs for two of the generic handler registration limits on `MediatRServiceConfiguration` say "To Disable this constraint, set the value to 0", but `0` doesn't disable either of them. Both problems only affect apps with `RegisterGenericHandlers = true`.
> 
> ## `MaxGenericTypeRegistrations = 0` rejects every generic handler
> 
> `ServiceRegistrar.GenerateCombinations` checks this limit only when `MaxGenericTypeParameters > 0`, instead of when `MaxGenericTypeRegistrations > 0`:
> 
> ```csharp
> if (MaxGenericTypeParameters > 0 && totalCombinations > MaxGenericTypeRegistrations)
> ```
> 
> With the default `MaxGenericTypeParameters = 10`, setting `MaxGenericTypeRegistrations = 0` makes registration throw as soon as any generic handler is found:
> 
> ```
> System.ArgumentException : Error registering the generic type: . The total number of generic type registrations exceeds the maximum allowed (0).

tests added — in these repos the names read as sentences, so they say what the author thought they were doing:

- `ShouldRegisterGenericHandlersWhenRegistrationsLimitIsDisabled`
- `ShouldEnforceRegistrationsLimitWhenTypeParametersLimitIsDisabled`
- `ShouldRegisterGenericHandlersWhenRegistrationTimeoutIsDisabled`

the change to the source:

`src/MediatR/Registration/ServiceRegistrar.cs`

```diff
@@ -28,7 +28,8 @@ public static void SetGenericRequestHandlerRegistrationLimitations(MediatRServic
 
     public static void AddMediatRClassesWithTimeout(IServiceCollection services, MediatRServiceConfiguration configuration)
     {
-        using(var cts = new CancellationTokenSource(RegistrationTimeout))
+        // A timeout of 0 or less disables it. CancellationTokenSource would otherwise cancel immediately for 0
+        using(var cts = new CancellationTokenSource(RegistrationTimeout > 0 ? RegistrationTimeout : Timeout.Infinite))
         {
             try
             {
@@ -270,7 +271,7 @@ public static List<List<Type>> GenerateCombinations(Type requestType, List<List<
             foreach (var list in lists)
             {
                 totalCombinations *= list.Count;
-                if (MaxGenericTypeParameters > 0 && totalCombinations > MaxGenericTypeRegistrations)
+                if (MaxGenericTypeRegistrations > 0 && totalCombinations > MaxGenericTypeRegistrations)
                     throw new ArgumentException($"Error registering the generic type: {requestType.FullName}. The total number of generic type registrations exceeds the maximum allowed ({MaxGenericTypeRegistrations}).");
             }
         }

```

https://github.com/jbogard/MediatR/pull/1197

my verdict: keep    reason: the guard checked MaxGenericTypeParameters > 0 instead of MaxGenericTypeRegistrations > 0, so the documented disable value of 0 threw instead of disabling - reporter confirmed in issue #1196

---

### 4. jbogard/MediatR#1190 — suggestion: **UNDECIDED** (no decisive signal)

**License validation: isolate from the host app's CryptoProviderFactory**

evidence:
- no in-repo changelog in this project — the diff and the issue below are the evidence

`61+/3-` across 1 source file(s)

tests added — in these repos the names read as sentences, so they say what the author thought they were doing:

- `Validation_DoesNotUseHostAppCryptoProviderFactory`
- `Release`

the change to the source:

`src/MediatR/Licensing/LicenseAccessor.cs`

```diff
@@ -101,6 +101,12 @@ private License Initialize()
             "2LTtdJV2b0mYoRqChRCfcqnbpKvsiCcDYwJ+qPtvQXWXozOhGo02/V0SWMFBdbZHUzpEytIiEcojo7Vbq5mQmt4lg92auyPKsWq6qSmCVZCUuL/kpYqLCit4yUC0YqZfw4H9zLf1yAIOgyXQf1x6g+kscDo1pWAniSl9a9l/LXRVEnGz+OfeUrN/5gzpracGUY6phx6T09UCRuzi4YqqO4VJzL877W0jCW2Q7jMzHxOK04VSjNc22CADuCd34mrFs23R0vVm1DVLYtPGD76/rGOcxO6vmRc7ydBAvt1IoUsrY0vQ2rahp51YPxqqhKPd8nNOomHWblCCA7YUeV3C1Q==")
     };
 
+    // Isolated from the process-wide CryptoProviderFactory.Default, which the host app may customize and
+    // whose signature provider cache it shares. IdentityModel reports any failure there as an IDX10511
+    // signature mismatch, indistinguishable from a corrupted key. Validation runs once per process,
+    // so skipping the cache costs nothing noticeable.
+    private static readonly CryptoProviderFactory LicenseCryptoProviderFactory = new() { CacheSignatureProviders = false };
+
     internal Claim[] ValidateKey(string licenseKey)
     {
         if (!IsWellFormed(licenseKey))
@@ -127,7 +133,8 @@ internal Claim[] ValidateKey(string licenseKey)
 
             var key = new RsaSecurityKey(LicenseKeyParameters)
             {
-                KeyId = "LuckyPennySoftwareLicenseKey/bbb13acb59904d89b4cb1c85f088ccf9"
+                KeyId = "LuckyPennySoftwareLicenseKey/bbb13acb59904d89b4cb1c85f088ccf9",
+                CryptoProviderFactory = LicenseCryptoProviderFactory
             };
 
             var parms = new TokenValidationParameters

```

https://github.com/jbogard/MediatR/pull/1190

my verdict: keep    reason: valid license key was reported as corrupted when the host app
customised the shared crypto factory — wrong behaviour, not missing behaviour

---

### 5. NLog/NLog#6376 — suggestion: **UNDECIDED** (evidence is mixed — read the diff)

**Fix unobserved timeout exceptions after FlushAsync completes**

evidence:
- no in-repo changelog in this project — the diff and the issue below are the evidence
- title reads as a fix: "Fix unobserved timeout exceptions after FlushAsync completes"

`57+/3-` across 1 source file(s)

tests added — in these repos the names read as sentences, so they say what the author thought they were doing:

- `FlushAsync_CancellationAfterSuccess_NoUnobservedException`

the change to the source:

`src/NLog/LogFactory.cs`

```diff
@@ -712,9 +712,13 @@ public System.Threading.Tasks.Task FlushAsync(System.Threading.CancellationToken
             }
 
             var timeout = cancellationToken.CanBeCanceled ? -1 : (int)DefaultFlushTimeout.TotalMilliseconds;
-            var flushTimeout = System.Threading.Tasks.Task.Delay(timeout, cancellationToken).ContinueWith(prevTask => throw new System.Threading.Tasks.TaskCanceledException("NLog LogFactory Flush Timeout"), CancellationToken.None, System.Threading.Tasks.TaskContinuationOptions.ExecuteSynchronously, System.Threading.Tasks.TaskScheduler.Default);
-            flushTimeout.ContinueWith(prevTask => flushTimeoutHandler.Invoke(null), CancellationToken.None, System.Threading.Tasks.TaskContinuationOptions.ExecuteSynchronously, System.Threading.Tasks.TaskScheduler.Default);
-            return System.Threading.Tasks.TaskExtensions.Unwrap(System.Threading.Tasks.Task.WhenAny(flushCompleted.Task, flushTimeout));
+            System.Threading.Tasks.Task.Delay(timeout, cancellationToken).ContinueWith(prevTask =>
+            {
+                // Complete the same task for both outcomes, so a late timeout cannot leave an unobserved exception.
+                if (flushCompleted.TrySetException(new System.Threading.Tasks.TaskCanceledException("NLog LogFactory Flush Timeout")))
+                    flushTimeoutHandler.Invoke(null);
+            }, CancellationToken.None, System.Threading.Tasks.TaskContinuationOptions.ExecuteSynchronously, System.Threading.Tasks.TaskScheduler.Default);
+            return flushCompleted.Task;
         }
 #endif

```

https://github.com/NLog/NLog/pull/6376

my verdict: keep    reason: a successful FlushAsync left a faulted timeout task unobserved, raising TaskScheduler.UnobservedTaskException in the host app - wrong behaviour

---

### 6. NLog/NLog#6378 — suggestion: **UNDECIDED** (no decisive signal)

**ReplaceLayoutRendererWrapper - IgnoreCase with ordinal comparison**

evidence:
- no in-repo changelog in this project — the diff and the issue below are the evidence

`24+/1-` across 1 source file(s)

tests added — in these repos the names read as sentences, so they say what the author thought they were doing:

- `ReplaceTestIgnoreCaseTurkishCulture`

the change to the source:

`src/NLog/LayoutRenderers/Wrappers/ReplaceLayoutRendererWrapper.cs`

```diff
@@ -119,7 +119,7 @@ protected override string Transform(string text)
         {
             if (IgnoreCase || WholeWords)
             {
-                var stringComparer = IgnoreCase ? StringComparison.CurrentCultureIgnoreCase : StringComparison.CurrentCulture;
+                var stringComparer = IgnoreCase ? StringComparison.OrdinalIgnoreCase : StringComparison.Ordinal;
                 return StringHelpers.Replace(text, _searchFor, _replaceWith, stringComparer, WholeWords);
             }
             else

```

https://github.com/NLog/NLog/pull/6378

my verdict: drop    reason: same root cause as #6377, the author's own follow-up sweep of the identical StringComparison defect at a second code site. One bug, one instance.
was culture-sensitive; the non-ignoreCase branch was already ordinal — wrong behaviour

---

### 7. NLog/NLog#6377 — suggestion: **UNDECIDED** (no decisive signal)

**ConsoleWordHighlightingRule - IgnoreCase should not depend on current culture**

evidence:
- no in-repo changelog in this project — the diff and the issue below are the evidence

`27+/1-` across 1 source file(s)

tests added — in these repos the names read as sentences, so they say what the author thought they were doing:

- `WordHighlightingTextIgnoreCaseTurkishCulture`

the change to the source:

`src/NLog/Targets/ConsoleWordHighlightingRule.cs`

```diff
@@ -301,7 +301,7 @@ private int FindNextWordForHighlighting(string needle, string haystack, int? pre
             int index = prevIndex.HasValue ? prevIndex.Value + needle.Length : 0;
             while (index >= 0)
             {
-                index = IgnoreCase ? haystack.IndexOf(needle, index, System.StringComparison.CurrentCultureIgnoreCase) : haystack.IndexOf(needle, index, StringComparison.Ordinal);
+                index = IgnoreCase ? haystack.IndexOf(needle, index, StringComparison.OrdinalIgnoreCase) : haystack.IndexOf(needle, index, StringComparison.Ordinal);
                 if (index < 0 || !WholeWords)
                     return index;

```

https://github.com/NLog/NLog/pull/6377

my verdict: keep    reason: ignoreCase highlighting failed under tr-TR because the comparison was culture-sensitive; the non-ignoreCase branch was already ordinal - wrong behaviour, not missing behaviour
fix at a second code site, the author's own follow-up sweep. One bug, one instance.

---

### 8. NLog/NLog#6348 — suggestion: **keep** (clear)

**LayoutParser - Fallback to Layout-Type-Alias when unknown LayoutRenderer**

evidence:
- no in-repo changelog in this project — the diff and the issue below are the evidence
- linked issue #4964: "Fallback to Layout-Type-Alias when unknown LayoutRenderer"
-   the reporter describes something behaving wrongly (weight 2 - written before any fix existed)

`79+/18-` across 1 source file(s)

**the reporter wrote** (issue #4964):

> Instead of having to do this:
> 
> ```xml
> <target name="hello">
>     <layout type="mylayout" />
> </target>
> ```
> 
> Then it could be nice one could also do this:
> 
> ```xml
> <target name="hello" layout="${mylayout}" />
> ```
> 

tests added — in these repos the names read as sentences, so they say what the author thought they were doing:

- `Parse_LayoutTypeAliasFallback_JsonLayout`
- `Parse_LayoutTypeAliasFallback_CustomLayoutWithAmbientWrapper`

the change to the source:

`src/NLog/Layouts/LayoutParser.cs`

```diff
@@ -422,12 +422,13 @@ private static LayoutRenderer ParseLayoutRenderer(ConfigurationItemFactory confi
             Debug.Assert(ch == '{', "'{' expected in layout specification");
 
             string typeName = ParseLayoutRendererTypeName(stringReader);
-            var layoutRenderer = GetLayoutRenderer(typeName, configurationItemFactory, throwConfigExceptions);
+            var layoutRenderer = GetLayoutRenderer(typeName, configurationItemFactory, throwConfigExceptions, out var layout);
 
             Dictionary<Type, LayoutRenderer>? wrappers = null;
             List<LayoutRenderer>? orderedWrappers = null;
 
             string? previousParameterName = null;
+            var targetRenderer = (IRenderable?)layout ?? layoutRenderer;
 
             ch = stringReader.Read();
             while (ch != -1 && ch != '}')
@@ -438,9 +439,9 @@ private static LayoutRenderer ParseLayoutRenderer(ConfigurationItemFactory confi
                     stringReader.Read(); // skip the '='
 
                     parameterName = parameterName.Trim();
-                    LayoutRenderer parameterTarget = layoutRenderer;
+                    var parameterTarget = targetRenderer;
 
-                    if (!PropertyHelper.TryGetPropertyInfo(configurationItemFactory, layoutRenderer, parameterName, out var propertyInfo))
+                    if (!PropertyHelper.TryGetPropertyInfo(configurationItemFactory, parameterTarget, parameterName, out var propertyInfo))
                     {
                         if (TryResolveAmbientLayoutWrapper(parameterName, configurationItemFactory, ref wrappers, ref orderedWrappers, out var layoutWrapper) && layoutWrapper != null)
                         {
@@ -478,10 +479,10 @@ private static LayoutRenderer ParseLayoutRenderer(ConfigurationItemFactory confi
                 }
                 else
                 {
-                    parameterName = SetDefaultPropertyValue(parameterName, layoutRenderer, configurationItemFactory, throwConfigExceptions);
+                    parameterName = SetDefaultPropertyValue(parameterName, targetRenderer, configurationItemFactory, throwConfigExceptions);
                 }
 
-                previousParameterName = ValidatePreviousParameterName(previousParameterName, parameterName, layoutRenderer, throwConfigExceptions);
+                previousParameterName = ValidatePreviousParameterName(previousParameterName, parameterName, targetRenderer, throwConfigExceptions);
 
                 ch = stringReader.Read();
             }
@@ -549,11 +550,11 @@ private static LayoutRenderer BuildCompleteLayoutRen

... diff truncated ...
```

https://github.com/NLog/NLog/pull/6348

my verdict: drop    reason: issue #4964 is a feature request — "it could be nice one
could also do this", with a working work-around. New syntax added, nothing was behaving wrongly.

---

### 9. NLog/NLog#6308 — suggestion: **UNDECIDED** (no decisive signal)

**DefaultJsonSerializer - Escape keys of expando objects**

evidence:
- no in-repo changelog in this project — the diff and the issue below are the evidence

`19+/1-` across 2 source file(s)

public members ADDED by this PR (a new capability usually adds one; a fix usually does not):

- `public bool IsExpandoObject =`

tests added — in these repos the names read as sentences, so they say what the author thought they were doing:

- `SerializeBadStringKeyExpandoDict_Test`

the change to the source:

`src/NLog/Internal/ObjectReflectionCache.cs`

```diff
@@ -350,6 +350,8 @@ public PropertyValue(object owner, FastPropertyLookup fastProperty)
 
             public bool IsSimpleValue => _properties.Length == 0 && (_fastLookup is null || _fastLookup.Length == 0);
 
+            public bool IsExpandoObject => _properties.Length == 0 && _fastLookup?.Length == 1 && _fastLookup[0].Name.Length == 0;
+
             public object ObjectValue => _object;
 
             internal ObjectPropertyList(object value, PropertyInfo[] properties, FastPropertyLookup[]? fastLookup)

```

`src/NLog/Targets/DefaultJsonSerializer.cs`

```diff
@@ -701,6 +701,7 @@ private bool SerializeObjectProperties(ObjectReflectionCache.ObjectPropertyList
             destination.Append('{');
 
             string? jsonPropertyDelimeter = null;
+            bool escapePropertyNames = objectPropertyList.IsExpandoObject;   // Expando keys can contain any character
 
             foreach (var propertyValue in objectPropertyList)
             {
@@ -713,7 +714,12 @@ private bool SerializeObjectProperties(ObjectReflectionCache.ObjectPropertyList
 
                     destination.Append(jsonPropertyDelimeter);
 
-                    QuoteValue(destination, propertyValue.Name);
+                    destination.Append('"');
+                    if (escapePropertyNames)
+                        AppendStringEscape(destination, propertyValue.Name, options);
+                    else
+                        destination.Append(propertyValue.Name);
+                    destination.Append('"');
                     destination.Append(':');
 
                     var objTypeCode = propertyValue.TypeCode;

```

https://github.com/NLog/NLog/pull/6308

my verdict: keep    reason: expando and header dictionary keys were written unescaped,
so a key containing a quote produced invalid JSON that System.Text.Json and jq could not
parse — wrong output, not missing capability

---

### 10. fluentassertions/fluentassertions#3282 — suggestion: **UNDECIDED** (evidence is mixed — read the diff)

**Fix JsonNodeAssertions.HaveProperty/NotHaveProperty for properties with explicit null values**

evidence:
- no in-repo changelog in this project — the diff and the issue below are the evidence
- title reads as a fix: "Fix JsonNodeAssertions.HaveProperty/NotHaveProperty for properties wit"
- documentation changed (1 file(s)) — neutral in these repos, the docs cover configuration
- linked issue #3281: "JsonNodeAssertions.HaveProperty/NotHaveProperty cannot distinguish an absent property from"

`33+/2-` across 1 source file(s), 1 doc file(s)

**the reporter wrote** (issue #3281):

> ## Description
> 
> `JsonNodeAssertions<T>.HaveProperty` / `NotHaveProperty` use `Subject?[code] is null` (or `!= null`) to decide whether a property exists:
> 
> https://github.com/fluentassertions/fluentassertions/blob/main/Src/FluentAssertions/Specialized/JsonNodeAssertions.cs
> 
> ```csharp
> public AndConstraint<JsonNodeAssertions<T>> NotHaveProperty(string code, ...)
> {
>     CurrentAssertionChain
>         ...
>         .ForCondition(Subject?[code] is null)
>         .FailWith("Did not expect {context:JSON node} to have property {0}{reason}.", code);
>     ...

tests added — in these repos the names read as sentences, so they say what the author thought they were doing:

- `A_property_with_an_explicit_null_value_is_considered_present`
- `A_property_with_an_explicit_null_value_is_not_considered_absent`

the change to the source:

`Src/FluentAssertions/Specialized/JsonNodeAssertions.cs`

```diff
@@ -42,12 +42,14 @@ protected override string Identifier
     public AndWhichConstraint<JsonNodeAssertions<T>, JsonNode> HaveProperty(string code,
         [StringSyntax("CompositeFormat")] string because = "", params object[] becauseArgs)
     {
+        bool hasProperty = Subject is JsonObject obj && obj.TryGetPropertyValue(code, out _);
+
         CurrentAssertionChain
             .BecauseOf(because, becauseArgs)
             .ForCondition(Subject is not null)
             .FailWith("Cannot assert the existence of a property on a <null> JSON node{reason}.")
             .Then
-            .ForCondition(Subject?[code] != null)
+            .ForCondition(hasProperty)
             .FailWith("Expected {context:JSON node} to have property {0}{reason}.", code);
 
         return new AndWhichConstraint<JsonNodeAssertions<T>, JsonNode>(this, Subject?[code]);
@@ -67,12 +69,14 @@ public AndWhichConstraint<JsonNodeAssertions<T>, JsonNode> HaveProperty(string c
     public AndConstraint<JsonNodeAssertions<T>> NotHaveProperty(string code,
         [StringSyntax("CompositeFormat")] string because = "", params object[] becauseArgs)
     {
+        bool hasProperty = Subject is JsonObject obj && obj.TryGetPropertyValue(code, out _);
+
         CurrentAssertionChain
             .BecauseOf(because, becauseArgs)
             .ForCondition(Subject is not null)
             .FailWith("Cannot assert the existence of a property on a <null> JSON node{reason}.")
             .Then
-            .ForCondition(Subject?[code] is null)
+            .ForCondition(!hasProperty)
             .BecauseOf(because, becauseArgs)
             .FailWith("Did not expect {context:JSON node} to have property {0}{reason}.", code);

```

https://github.com/fluentassertions/fluentassertions/pull/3282

my verdict: keep   reason: HaveProperty and NotHaveProperty both returned the opposite
of the truth for a property explicitly set to null, because JsonObject's indexer cannot
distinguish an absent key from a null-valued one — false test results downstream

---

### 11. fluentassertions/fluentassertions#3198 — suggestion: **UNDECIDED** (evidence is mixed — read the diff)

**BeEmpty for IEnumerable<T> assertions now lists the first 10 items in…**

evidence:
- no in-repo changelog in this project — the diff and the issue below are the evidence
- title reads as an addition: "BeEmpty for IEnumerable<T> assertions now lists the first 10 items in…"
- documentation changed (1 file(s)) — neutral in these repos, the docs cover configuration
- linked issue #2782: "`BeEmpty()` no longer lists all items in the collection in the error message"
-   the reporter describes something behaving wrongly (weight 2 - written before any fix existed)

`30+/9-` across 1 source file(s), 1 doc file(s)

**the reporter wrote** (issue #2782):

> ### Description
> 
> First off: thanks for the awesome library! We've been using it for a few years now and it's been a huge boon to our tests :)
> 
> This is kind of a https://xkcd.com/1172/ situation, but I thought it'd be at least worth writing down to see what other people think.
> 
> Previously, using `foo.Should().BeEmpty()` on a non-empty collection would produce a result like "expected foo to be empty, but was {1, 2, 3}". Now it produces an error like "expected foo to be empty, but found at least one item {1}". 
> 
> This is annoying in the case where the test needs to be re-run multiple times to discover more unexpected items in the collection, especially if the test is slow to run or can only be run on the CI server. An example in our case is checking for dlls that are part of the installed product which aren't authenticode-signed.
> 
> ### Reproduction Steps
> 
> ```csharp
> [Test]

tests added — in these repos the names read as sentences, so they say what the author thought they were doing:

- `When_asserting_non_empty_collection_is_empty_it_should_take_up_to_ten_elements`

the change to the source:

`Src/FluentAssertions/Collections/GenericCollectionAssertions.cs`

```diff
@@ -42,6 +42,7 @@ public class GenericCollectionAssertions<TCollection, T, TAssertions> : Referenc
     where TCollection : IEnumerable<T>
     where TAssertions : GenericCollectionAssertions<TCollection, T, TAssertions>
 {
+    private const int MaxItemsShownOnBeEmptyFailure = 10;
     private readonly AssertionChain assertionChain;
 
     public GenericCollectionAssertions(TCollection actualValue, AssertionChain assertionChain)
@@ -285,17 +286,17 @@ public AndConstraint<TAssertions> AllBeOfType(Type expectedType, [StringSyntax("
     /// </param>
     public AndConstraint<TAssertions> BeEmpty([StringSyntax("CompositeFormat")] string because = "", params object[] becauseArgs)
     {
-        var singleItemArray = Subject?.Take(1).ToArray();
+        var firstItems = Subject?.Take(MaxItemsShownOnBeEmptyFailure).ToArray();
 
         assertionChain
             .BecauseOf(because, becauseArgs)
             .WithExpectation("Expected {context:collection} to be empty{reason}, ", chain => chain
-                .Given(() => singleItemArray)
+                .Given(() => firstItems)
                 .ForCondition(subject => subject is not null)
                 .FailWith("but found <null>.")
                 .Then
                 .ForCondition(subject => subject.Length == 0)
-                .FailWith("but found at least one item {0}.", singleItemArray));
+                .FailWith("but found at least these items {0}.", firstItems));
 
         return new AndConstraint<TAssertions>((TAssertions)this);
     }

```

https://github.com/fluentassertions/fluentassertions/pull/3198

my verdict: drop    reason: the assertion's verdict was always correct — only the
failure message's verbosity changed, from 1 item to an arbitrary 10. The reporter frames it as
bikeshedding (cites xkcd 1172) and calls it annoying, not broken. The oracle asserts a message
containing exactly 10 items, a constant the defect does not determine.
---

### 12. fluentassertions/fluentassertions#3150 — suggestion: **keep** (clear)

**Prevent a crash while formatting a collection with nested empty collections**

evidence:
- no in-repo changelog in this project — the diff and the issue below are the evidence
- title reads as a fix: "Prevent a crash while formatting a collection with nested empty collec"
- documentation changed (1 file(s)) — neutral in these repos, the docs cover configuration
- linked issue #3148: "Exception when using ContainInOrder and nested list-like data"
-   the reporter describes something behaving wrongly (weight 2 - written before any fix existed)

`414+/52-` across 3 source file(s), 1 doc file(s)

**the reporter wrote** (issue #3148):

> ### Description
> 
> `ContainInOrder` throws an unexpected error during formatting in the following case:
> - actual is a nested list
> - the first element of actual is empty
> 
> The error happens in `FluentAssertions.Formatting.FormattedObjectGraph.PossibleMultilineFragment.InsertLineOrFragment`.
> Possibly because Formatting the empty first element, resulted in an empty line.
> 
> ### Reproduction Steps
> 
> ```csharp
> public record Foo(int Bar);
> 

tests added — in these repos the names read as sentences, so they say what the author thought they were doing:

- `Can_render_an_empty_nested_collection_without_crashing`

the change to the source:

`Src/FluentAssertions/Execution/AssertionScope.cs`

```diff
@@ -210,7 +210,14 @@ public AssertionScope WithExpectation(string message, params object[] args)
             string actualReason = localReason?.Invoke() ?? string.Empty;
             string identifier = GetIdentifier();
 
-            return messageBuilder.Build(message, args, actualReason, contextData, identifier, fallbackIdentifier);
+            // As the message builder will aggressively remove trailing whitespace, we need to add it back if the message ends with a space
+            string padding = string.Empty;
+            if (message.EndsWith(" ", StringComparison.Ordinal))
+            {
+                padding = " ";
+            }
+
+            return messageBuilder.Build(message, args, actualReason, contextData, identifier, fallbackIdentifier).TrimEnd() + padding;
         };
 
         return this;

```

`Src/FluentAssertions/Execution/MessageBuilder.cs`

```diff
@@ -41,6 +41,19 @@ public string Build(string message, object[] messageArgs, string reason, Context
 
         message = FormatArgumentPlaceholders(message, messageArgs);
 
+        message = TrimLineEndings(message);
+
+        return message;
+    }
+
+    private static string TrimLineEndings(string message)
+    {
+        string[] lines = message.Split([Environment.NewLine], StringSplitOptions.None);
+        if (lines.Length > 1)
+        {
+            return string.Join(Environment.NewLine, lines.Select(line => line.TrimEnd()));
+        }
+
         return message;
     }

```

https://github.com/fluentassertions/fluentassertions/pull/3150


my verdict: keep    reason: formatting a nested collection whose first element is empty
threw ArgumentOutOfRangeException from String.Insert inside the formatter, so the assertion
produced a library stack trace instead of passing or failing readably (issue #3148)

---

### 13. fluentassertions/fluentassertions#3151 — suggestion: **UNDECIDED** (evidence is mixed — read the diff)

**Fix formatting exception when comparing strings containing braces**

evidence:
- no in-repo changelog in this project — the diff and the issue below are the evidence
- title reads as a fix: "Fix formatting exception when comparing strings containing braces"
- documentation changed (1 file(s)) — neutral in these repos, the docs cover configuration

`41+/4-` across 1 source file(s), 1 doc file(s)

tests added — in these repos the names read as sentences, so they say what the author thought they were doing:

- `When_string_contains_opening_brace_it_should_not_throw_format_exception`
- `When_long_string_contains_braces_it_should_display_properly`
- `Method`
- `Method`

the change to the source:

`Src/FluentAssertions/Primitives/StringEqualityStrategy.cs`

```diff
@@ -164,19 +164,20 @@ private string GetMismatchSegmentForLongStrings(string subject, string expected,
 
         if (IncludeFullDetails && wasTruncated)
         {
-            sb.AppendFormat(CultureInfo.InvariantCulture,
+            string fullDetails = string.Create(CultureInfo.InvariantCulture,
                 $"""
 
 
                  Full expectation:
 
-                 {expected.RenderAsIndentedBlock().AsNonFormattable()},
+                 {expected.RenderAsIndentedBlock()},
 
                  Full subject:
 
-                 {subject.RenderAsIndentedBlock().AsNonFormattable()}
+                 {subject.RenderAsIndentedBlock()}
 
                  """);
+            sb.Append(fullDetails);
         }
 
         return sb.ToString();

```

https://github.com/fluentassertions/fluentassertions/pull/3151

my verdict: keep    reason: Be() threw FormatException instead of reporting the
comparison when either string contained { or }, because an interpolated literal was passed to
AppendFormat and the inserted user text was re-parsed as a format string

---

### 14. fluentassertions/fluentassertions#3067 — suggestion: **UNDECIDED** (no decisive signal)

**Ensured WithTracing is safe when used with BeEquivalentTo globally**

evidence:
- no in-repo changelog in this project — the diff and the issue below are the evidence
- documentation changed (1 file(s)) — neutral in these repos, the docs cover configuration

`60+/1-` across 4 source file(s), 1 doc file(s)

tests added — in these repos the names read as sentences, so they say what the author thought they were doing:

- `Tracing_must_be_safe_when_executed_concurrently`

the change to the source:

`Src/FluentAssertions/Equivalency/EquivalencyValidationContext.cs`

```diff
@@ -82,6 +82,20 @@ public bool IsCyclicReference(object expectation)
 
     public ITraceWriter TraceWriter { get; set; }
 
+    /// <summary>
+    /// This method ensures that tracing starts with a fresh state when invoked.
+    /// </summary>
+    internal void ResetTracing()
+    {
+        // SMELL: We need to ensure that if tracing is enabled using the built-in internal writer,
+        // we start with a fresh instance of InternalTraceWriter. We can't add extend ITraceWriter
+        // as that would be a breaking change.
+        if (TraceWriter is InternalTraceWriter)
+        {
+            TraceWriter = new InternalTraceWriter();
+        }
+    }
+
     public override string ToString()
     {
         return Invariant($"{{Path=\"{CurrentNode.Subject.PathAndName}\"}}");

```

`Src/FluentAssertions/Equivalency/EquivalencyValidator.cs`

```diff
@@ -13,6 +13,8 @@ internal class EquivalencyValidator : IValidateChildNodeEquivalency
 
     public void AssertEquality(Comparands comparands, EquivalencyValidationContext context)
     {
+        context.ResetTracing();
+
         using var scope = new AssertionScope();
 
         RecursivelyAssertEquivalencyOf(comparands, context);

```

https://github.com/fluentassertions/fluentassertions/pull/3067

my verdict: keep    reason: a single InternalTraceWriter was reused across assertions when WithTracing was set globally, so traces accumulated between assertions and corrupted under concurrent use - issue #2619

---

### 15. DapperLib/Dapper#2274 — suggestion: **keep** (clear)

**Preserve primary exceptions in unbuffered grid reads**

evidence:
- no in-repo changelog in this project — the diff and the issue below are the evidence
- linked issue #2092: "SqlMapper.GridReader.ReadUnbufferedAsync possibly hiding exceptions"
-   the reporter describes something behaving wrongly (weight 2 - written before any fix existed)

`180+/3-` across 1 source file(s)

**the reporter wrote** (issue #2092):

> We're currently facing issues with querying multiple results and reading each of them unbuffered.
> 
> After investigating the [Dapper source code](https://github.com/DapperLib/Dapper/blob/52160dc44699ec7eb5ad57d0dddc6ded4662fcb9/Dapper/SqlMapper.GridReader.Async.cs#L268) I think we may have some exception that is being hidden by Dapper. Our stack trace reveals an exception being thrown in `OnAfterGridAsync` which is being called in a `finally` block. I understand that this block is necessary.
> 
> ```csharp
> async Task Main()
> {
>     await foreach (var record in ReadUnbufferedAsync())
>     {
>         // ...
>     }
> }
> 
> private async Task OnAfterGridAsync()

tests added — in these repos the names read as sentences, so they say what the author thought they were doing:

- `ReadUnbufferedAsync_PreservesReadException`
- `ReadUnbufferedAsync_PreservesConversionException`
- `ReadUnbufferedAsync_PropagatesNextResultException`
- `ReadUnbufferedAsync_AdvancesToNextGrid`

the change to the source:

`Dapper/SqlMapper.GridReader.Async.cs`

```diff
@@ -261,16 +261,35 @@ private IAsyncEnumerable<T> ReadAsyncUnbufferedImpl<T>(Type type)
 
             private async IAsyncEnumerable<T> ReadUnbufferedAsync<T>(int index, Func<DbDataReader, object> deserializer, [EnumeratorCancellation] CancellationToken cancel)
             {
+                bool faulted = false;
                 try
                 {
-                    while (index == ResultIndex && await reader!.ReadAsync(cancel).ConfigureAwait(false))
+                    while (index == ResultIndex)
                     {
-                        yield return ConvertTo<T>(deserializer(reader));
+                        T value;
+                        try
+                        {
+                            if (!await reader!.ReadAsync(cancel).ConfigureAwait(false)) break;
+                            value = ConvertTo<T>(deserializer(reader));
+                        }
+                        catch
+                        {
+                            faulted = true;
+                            throw;
+                        }
+                        yield return value;
                     }
                 }
                 finally // finally so that First etc progresses things even when multiple rows
                 {
-                    await OnAfterGridAsync(index).ConfigureAwait(false);
+                    try
+                    {
+                        await OnAfterGridAsync(index).ConfigureAwait(false);
+                    }
+                    catch when (faulted)
+                    {
+                        // Preserve the read or conversion error if advancing the grid also fails.
+                    }
                 }
             }

```

https://github.com/DapperLib/Dapper/pull/2274

my verdict: keep    reason: the original exception from an unbuffered grid read was replaced by a later one and lost, so the caller saw the wrong failure - issue #2092, ReadUnbufferedAsync hiding exceptions

---

### 16. DapperLib/Dapper#2279 — suggestion: **keep** (clear)

**Report getter-only properties in output parameter errors**

evidence:
- no in-repo changelog in this project — the diff and the issue below are the evidence
- linked issue #1148: "Poor error message when using 'DynamicParameter.Output<T>' on property without setter"
-   the reporter describes something behaving wrongly (weight 2 - written before any fix existed)

`91+/2-` across 1 source file(s)

**the reporter wrote** (issue #1148):

> I was playing around with the `Output<T>´ method on a `DynamicParameters` instance and it took me a crazy amount of time to figure out the problem I was having.
> 
> Here is a sample piece of code:
> ```csharp
> var template = new 
> {
>     skipCount = 1,
>     takeCount = 2,
>     totalCount = default(long?)
> };
> var parameters = new DynamicParameters(template)
>     .Output(template, t => t.totalCount);
> ```
> 

tests added — in these repos the names read as sentences, so they say what the author thought they were doing:

- `Output_RejectsAnonymousPropertyWithHelpfulError`
- `Output_RejectsGetterOnlyPropertyWithHelpfulError`
- `Output_RejectsNestedGetterOnlyPropertyWithHelpfulError`
- `Output_PopulatesPublicSetter`
- `Output_PopulatesPrivateSetter`
- `Output_PopulatesNestedPropertyThroughGetterOnlyParent`
- `Output_PopulatesField`

the change to the source:

`Dapper/DynamicParameters.cs`

```diff
@@ -445,8 +445,9 @@ static void ThrowInvalidChain()
             var lastMember = lastMemberAccess.Member;
             if (lastMember is PropertyInfo property)
             {
-                var set = property.GetSetMethod(true);
-                il.Emit(OpCodes.Callvirt, set!); // SET
+                var set = property.GetSetMethod(true)
+                    ?? throw new InvalidOperationException($"Property '{property.Name}' must have a setter to be used as an output parameter.");
+                il.Emit(OpCodes.Callvirt, set); // SET
             }
             else
             {

```

https://github.com/DapperLib/Dapper/pull/2279

my verdict: keep    reason: a getter-only property passed null into ILGenerator.Emit, surfacing as ArgumentNullException with the internal parameter name "meth" instead of a usable error - issue #1148

---

### 17. DapperLib/Dapper#2218 — suggestion: **keep** (clear)

**Fix cache corruption due to CollectCacheGarbage call during GridReader/Async queries**

evidence:
- no in-repo changelog in this project — the diff and the issue below are the evidence
- title reads as a fix: "Fix cache corruption due to CollectCacheGarbage call during GridReader"
- linked issue #1169: "Dapper looses parameters"
-   the reporter describes something behaving wrongly (weight 2 - written before any fix existed)

`254+/2-` across 1 source file(s)

**the reporter wrote** (issue #1169):

> In some rare cases Dapper sends requests to SQLServer without parameters. I was able to reproduce it in test project:  
> https://github.com/dj-raphael/Dapper-test-lost-parameters
> 
> To reproduce, you should start this project in Visual Studio in Debug mode and wait for about a minute. However we encounter this problem from time to time (very rarely) in Release build on our production server. Here is the screenshot of exception we get:  
> https://github.com/dj-raphael/Dapper-test-lost-parameters/blob/master/exception.png
> 
> Here is the log obtained using [MiniProfiler.Integrations](https://github.com/vndevpro/MiniProfiler.Integrations) library, I'm logging sql request before it was sent to SQLServer
> ```csharp
> try
> {
>     ...
>     var result = await connection.QueryAsync(sql.ToString(), map: Map, types: types, splitOn: splitOn, param: parameterValues).ConfigureAwait(false);
> }
> catch (Sq

tests added — in these repos the names read as sentences, so they say what the author thought they were doing:

- `AsyncMultiMap_ListExpansion_SurvivesCacheEvictionMidQuery`
- `AsyncMultiMap_ScalarParameters_SurviveCacheEvictionMidQuery`
- `GridReader_DoesNotPoisonParamReaderForColocatedQuery`

the change to the source:

`Dapper/SqlMapper.cs`

```diff
@@ -1863,11 +1863,13 @@ private static CacheInfo GetCacheInfo(Identity identity, object? exampleParamete
                 if (identity.ParametersType is not null)
                 {
                     Action<IDbCommand, object?> reader;
-                    if (exampleParameters is IDynamicParameters)
+                    if (exampleParameters is IDynamicParameters
+                        || (exampleParameters is null && typeof(IDynamicParameters).IsAssignableFrom(identity.ParametersType)))
                     {
                         reader = (cmd, obj) => ((IDynamicParameters)obj!).AddParameters(cmd, identity);
                     }
-                    else if (exampleParameters is IEnumerable<KeyValuePair<string, object>>)
+                    else if (exampleParameters is IEnumerable<KeyValuePair<string, object>>
+                        || (exampleParameters is null && typeof(IEnumerable<KeyValuePair<string, object>>).IsAssignableFrom(identity.ParametersType)))
                     {
                         reader = (cmd, obj) =>
                         {

```

https://github.com/DapperLib/Dapper/pull/2218

my verdict: keep    reason: a race with CollectCacheGarbage let a second GetCacheInfo
call with null exampleParameters install a wrong parameter reader, which then broke every
later query for that Identity — issue #1169, Dapper sending SQL without its parameters in production

---

### 18. jbogard/MediatR#1174 — suggestion: **UNDECIDED** (no decisive signal)

**Run license validation off the Mediator construction path**

evidence:
- no in-repo changelog in this project — the diff and the issue below are the evidence

`123+/7-` across 2 source file(s)

tests added — in these repos the names read as sentences, so they say what the author thought they were doing:

- `License_validation_runs_off_the_construction_thread`
- `Dispose`

the change to the source:

`src/MediatR/Licensing/LicenseAccessor.cs`

```diff
@@ -80,7 +80,11 @@ private Claim[] ValidateKey(string licenseKey)
             ValidateLifetime = false
         };
 
-        var validateResult = Task.Run(() => handler.ValidateTokenAsync(licenseKey, parms)).GetAwaiter().GetResult();
+        // Runs on the dedicated background thread started during Mediator construction
+        // (see MediatRServiceCollectionExtensions.CheckLicense / AutoMapper #4640), so there is
+        // no SynchronizationContext to deadlock on; local JWT validation completes synchronously,
+        // so this does not depend on the thread pool.
+        var validateResult = handler.ValidateTokenAsync(licenseKey, parms).GetAwaiter().GetResult();
         if (!validateResult.IsValid)
         {
             _logger.LogCritical(validateResult.Exception, "Error validating the Lucky Penny software license key");

```

`src/MediatR/MicrosoftExtensionsDI/MediatRServiceCollectionExtensions.cs`

```diff
@@ -1,5 +1,7 @@
 using System;
 using System.Linq;
+using System.Threading;
+using System.Threading.Tasks;
 using MediatR;
 using MediatR.Licensing;
 using MediatR.Pipeline;
@@ -60,16 +62,44 @@ public static IServiceCollection AddMediatR(this IServiceCollection services,
     
     internal static void CheckLicense(this IServiceProvider serviceProvider)
     {
-        if (LicenseChecked == false)
+        if (LicenseChecked)
         {
-            var licenseAccessor = serviceProvider.GetRequiredService<LicenseAccessor>();
-            var licenseValidator = serviceProvider.GetRequiredService<LicenseValidator>();
-            
-            var license = licenseAccessor.Current;
-            licenseValidator.Validate(license);
+            return;
         }
 
+        // Resolve the license services synchronously so a missing registration still surfaces
+        // on the caller. The resolutions are cheap; only the JWT validation below is expensive.
+        var licenseAccessor = serviceProvider.GetRequiredService<LicenseAccessor>();
+        var licenseValidator = serviceProvider.GetRequiredService<LicenseValidator>();
+
         LicenseChecked = true;
+
+        // License validation is logging-only — it gates no Mediator behavior. Running it on the
+        // Mediator construction path is unsafe: under a lazily-built DI singleton the container
+        // holds its build lock, and a cold-start thread-pool starvation then deadlocks the whole
+        // app (same root cause as AutoMapper #4640, which used Task.Run(...).GetResult() under a
+        // singleton-build lock). Offload the JWT validation to a dedicated background thread.
+        _ = Task.Factory.StartNew(
+            () => ValidateLicense(serviceProvider,

... diff truncated ...
```

https://github.com/jbogard/MediatR/pull/1174

my verdict: keep    reason: Mediator's constructor blocked on Task.Run(...).GetResult()
while holding the DI singleton-build lock, so a saturated thread pool on cold start deadlocked
the whole app — production dump referenced in AutoMapper #4640

---

### 19. jbogard/MediatR#1171 — suggestion: **keep** (clear)

**Treat blank license key as unconfigured (#1170)**

evidence:
- no in-repo changelog in this project — the diff and the issue below are the evidence
- linked issue #1170: "License validation logs FATAL when LicenseKey is set to empty/whitespace string"
-   the reporter describes something behaving wrongly (weight 2 - written before any fix existed)

`63+/5-` across 1 source file(s)

**the reporter wrote** (issue #1170):

> ## Description
> 
> When `MediatRServiceConfiguration.LicenseKey` (or the static `Mediator.LicenseKey`) is set to an empty or whitespace-only string — for example via a config binding where an env var was unset, or an `appsettings.json` placeholder that never got filled in — the license validation path logs a confusing FATAL/Critical error followed by the expected warning:
> 
> ```
> FATAL: Error validating the Lucky Penny software license key:
> System.ArgumentNullException: IDX10000: The parameter 'token' cannot be a 'null' or an empty object. (Parameter 'token')
> WARNING: You do not have a valid license key for the Lucky Penny software MediatR. ...
> ```
> 
> The FATAL is alarming and looks like a real failure, but it's actually just the result of passing an empty string into `JsonWebTokenHandler.ValidateTokenAsync`.
> 
> ## Root cause
> 

tests added — in these repos the names read as sentences, so they say what the author thought they were doing:

- `Should_return_unconfigured_license_for_missing_or_blank_key`
- `Should_return_unconfigured_license_when_static_key_is_blank`

the change to the source:

`src/MediatR/Licensing/LicenseAccessor.cs`

```diff
@@ -42,15 +42,14 @@ private License Initialize()
             }
 
             var key = _configuration?.LicenseKey
-                      ?? Mediator.LicenseKey
-                      ?? null;
-            
-            if (key == null)
+                      ?? Mediator.LicenseKey;
+
+            if (string.IsNullOrWhiteSpace(key))
             {
                 return new License();
             }
 
-            var licenseClaims = ValidateKey(key);
+            var licenseClaims = ValidateKey(key!);
             return licenseClaims.Any() 
                 ? new License(new ClaimsPrincipal(new ClaimsIdentity(licenseClaims))) 
                 : new License();

```

https://github.com/jbogard/MediatR/pull/1171

my verdict: keep    reason: a blank or whitespace LicenseKey was treated as configured, so validation logged FATAL for a key the user had simply left empty - issue #1170

---

### 20. jbogard/MediatR#1163 — suggestion: **UNDECIDED** (no decisive signal)

**Log warning when perpetual license cannot be applied due to missing build date**

evidence:
- no in-repo changelog in this project — the diff and the issue below are the evidence

`15+/5-` across 1 source file(s)

the change to the source:

`src/MediatR/Licensing/LicenseValidator.cs`

```diff
@@ -9,10 +9,14 @@ internal class LicenseValidator
     private readonly ILogger _logger;
     private readonly DateTimeOffset? _buildDate;
 
-    public LicenseValidator(ILoggerFactory loggerFactory, DateTimeOffset? buildDate = null)
+    public LicenseValidator(ILoggerFactory loggerFactory) : this(loggerFactory, BuildInfo.BuildDate)
+    {
+    }
+
+    public LicenseValidator(ILoggerFactory loggerFactory, DateTimeOffset? buildDate)
     {
         _logger = loggerFactory.CreateLogger("LuckyPennySoftware.MediatR.License");
-        _buildDate = buildDate ?? BuildInfo.BuildDate;
+        _buildDate = buildDate;
     }
 
     public void Validate(License license)
@@ -53,6 +57,11 @@ public void Validate(License license)
             }
             else
             {
+                if (license.IsPerpetual)
+                {
+                    _logger.LogWarning(
+                        "Your license for the Lucky Penny software MediatR has perpetual licensing enabled, but the build date could not be determined. Perpetual licensing cannot be applied. Please ensure the assembly metadata is correctly embedded at build time.");
+                }
                 errors.Add($"Your license for the Lucky Penny software MediatR expired {diff} days ago.");
             }
         }

```

https://github.com/jbogard/MediatR/pull/1163

my verdict: drop    reason: adds a LogWarning where none existed when a perpetual license has no build date. The expiration error it fell through to was correct; only the diagnostic was absent. New capability, not corrected behaviour.

---

### 21. jbogard/MediatR#1156 — suggestion: **UNDECIDED** (no decisive signal)

**Handling F# assemblies correctly by catching reflection exceptions an…**

evidence:
- no in-repo changelog in this project — the diff and the issue below are the evidence

`44+/4-` across 1 source file(s)

tests added — in these repos the names read as sentences, so they say what the author thought they were doing:

- `ShouldNotThrowWhenAssemblyThrowsReflectionTypeLoadException`

the change to the source:

`src/MediatR/Registration/ServiceRegistrar.cs`

```diff
@@ -76,7 +76,7 @@ public static void AddMediatRClasses(IServiceCollection services, MediatRService
             var arity = multiOpenInterface.GetGenericArguments().Length;
 
             var concretions = assembliesToScan
-                .SelectMany(a => a.DefinedTypes)
+                .SelectMany(a => a.GetLoadableDefinedTypes())
                 .Where(type => type.FindInterfacesThatClose(multiOpenInterface).Any())
                 .Where(type => type.IsConcrete() && type.IsOpenGeneric())
                 .Where(type => type.GetGenericArguments().Length == arity)
@@ -103,7 +103,7 @@ private static void ConnectImplementationsToTypesClosing(Type openRequestInterfa
         var genericInterfaces = new List<Type>();
 
         var types = assembliesToScan
-            .SelectMany(a => a.DefinedTypes)
+            .SelectMany(a => a.GetLoadableDefinedTypes())
             .Where(t => !t.ContainsGenericParameters || configuration.RegisterGenericHandlers)
             .Where(t => t.IsConcrete() && t.FindInterfacesThatClose(openRequestInterface).Any())
             .Where(configuration.TypeEvaluator)
@@ -233,7 +233,7 @@ private static (Type Service, Type Implementation) GetConcreteRegistrationTypes(
 
         var typesThatCanCloseForEachParameter = constraintsForEachParameter
             .Select(constraints => assembliesToScan
-                .SelectMany(assembly => assembly.GetTypes())
+                .SelectMany(assembly => assembly.GetLoadableDefinedTypes())
                 .Where(type => type.IsClass && !type.IsAbstract && constraints.All(constraint => constraint.IsAssignableFrom(type))).ToList()
             ).ToList();
 
@@ -385,6 +385,18 @@ private static void Fill<T>(this IList<T> list, T value)
         list.Add(value);
     }
 
+    private static IEnumerable<Type> GetLoadableDefinedTypes(this Assembly assembly)
+    {
+        try
+        {
+            return assembly.DefinedTypes;
+        }
+        catch (ReflectionTypeLoadException ex)
+        {
+            return ex.Types.OfType<Type>();
+        }
+    }
+
     private static bool HasNestedGenericResponseType(Type openBehaviorType)
     {
         var iface = openBehaviorType.GetInterfaces()
@@ -425,7 +437,7 @@ private static void RegisterClosedBehaviorsFromAssemblies(
         var behaviorParams  = openBehaviorType.GetGenericArguments();
 
         var requests = assemblies
-            .SelectMany(a => a.DefinedTypes)
+            .SelectMany(a => a.GetLoadableDefinedTypes())
             .Where(t => t.IsConcrete() && !t.ContainsGenericParameters)
             .SelectMany(t => t.

... diff truncated ...
```

https://github.com/jbogard/MediatR/pull/1156

my verdict: keep    reason: Assembly.DefinedTypes threw ReflectionTypeLoadException on F# assemblies, so AddMediatR() failed during DI registration and the app would not start - replaced with a loadable-types fallback. Evidence is the diff only: no linked issue and a one-line PR body.

---
