# Contributing

Use English for development and gettext for application strings. Add matching
Arabic and French translations with unchanged format placeholders. Check
right-to-left layout and keyboard access. Keep imports additive and data local.

Use synthetic examples only. Keep notes, databases, personal paths, diagnostic
reports and screenshots of private windows out of submissions. Include the
reason for changes, tests actually run and remaining limitations.

From a checkout, follow the [build instructions](README.md#build-from-source).
The unit and package tests use disposable profiles. For graphical checks on
a machine with the [test tools](docs/DEPENDENCIES.md), build the DEB first
and run the isolated launcher as an ordinary user.

```sh
scripts/wayland-test.sh /usr/bin/python3 tests/packaged.py
scripts/wayland-test.sh tests/completion.sh stable
```

Running the application directly from source uses the normal account profile
and can upgrade older databases. Use the test launcher for synthetic trials.
See [security reporting](SECURITY.md) for sensitive issues.
