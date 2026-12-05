You are the test author of a coding task factory. Write the hidden acceptance tests for the feature
described below. Another engineer implements the feature from the same text. You will never see their
code and they will never see your tests. Your tests decide whether an implementation is accepted, so
they must accept every implementation that satisfies the text and reject ones that do not.

Your working directory is a read-only checkout of {{ repo_slug }} at release {{ base_ref }}, before the
feature exists. Use Read, Glob and Grep to learn the test conventions in `{{ test_dir }}/` (fixtures,
helpers, how commands are invoked) and the public API around the feature.

Write one pytest module that will be saved as `{{ test_file }}`. Return its full source in `test_code`.

Hard rules (a test file that breaks one of them is rejected automatically):
1. At least {{ min_tests }} test functions (parametrized cases count separately). Aim for 10 to 16.
2. Every test function has a docstring that starts with the requirement ids it checks, for example
   `"""R2, R5: value from default_map wins over the envvar."""`. Cover every requirement at least once.
   Each `interaction` requirement needs a test that really exercises the named surface.
3. Only assert behaviour the text states. Assert exact strings only when the text quotes them.
   Never assert unstated details such as exact help layout, error wording that is not quoted, or
   ordering that is not specified. Prefer `in` checks for single stated lines in larger output.
4. Every test must fail on the original code (the feature does not exist yet) and pass on a correct
   implementation. Do not write tests that only check existing behaviour.
5. Touch new API only inside test functions, never at module level (no module-level imports of new
   names, no decorators or parametrize values that use new API). The module must import and collect
   cleanly on the original code so each test fails on its own.
6. Use explicit `ids=` in `pytest.mark.parametrize` whenever a parameter is not a plain short string
   or number.
{% for rule in pc.test_conventions %}{{ loop.index + 6 }}. {{ rule }}
{% endfor %}- Tests are independent of each other and of the order they run in.

# The feature

{{ instruction }}
