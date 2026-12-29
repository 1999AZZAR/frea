# Run Frea from a project

From the Frea checkout, add the launcher directory to the current Bash session.

```bash
export PATH="$PWD/src:$PATH"
frea --help
frea hela profiles
```

To keep this setting, use the absolute path to Frea's src directory in your shell profile. The launcher uses the checkout's virtual environment and preserves the working directory. HeLa keeps the workspace configured by its installer. Run `frea hela status` to compare both locations before editing files.
