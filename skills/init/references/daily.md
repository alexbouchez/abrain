# The dreaming, every day

One job for the whole machine, named `abrain-dreaming`, in the system's own scheduler. Look for it first, by the table. Ask at what hour, one when the machine is on, and from which repository: the one whose block names the workspaces to look after. The job starts in that folder:

```bash
<claude> --bg --name abrain-dreaming --permission-mode auto "/abrain:dreaming Put your questions with AskUserQuestion."
```

- `--bg`, not `-p`: the run waits with its questions in `claude agents`, under « Needs input », where the person answers. Written in its last message, they would stand among the finished runs.
- `<claude>` is the whole path of the program, and the job is given the `PATH` of this session: a scheduler has almost none, and without Python abrain's checks stop every write to Notion.

| | The job | To take it away |
|---|---|---|
| macOS | `~/Library/LaunchAgents/abrain-dreaming.plist`, `Label` the same name, `StartCalendarInterval`; `launchctl bootstrap gui/$(id -u) <file>` | `launchctl bootout gui/$(id -u)/abrain-dreaming`, then the file |
| Linux | a line of `crontab` that ends with `# abrain-dreaming` | that line |
| Windows | `Register-ScheduledTask -TaskName abrain-dreaming`, with `-StartWhenAvailable` in its settings | `Unregister-ScheduledTask -TaskName abrain-dreaming` |

Then have the scheduler start it once, which is a first dreaming. Done when `claude agents --json` shows it at work, and the person knows where to answer and how to stop it: `/abrain:init Stop the daily dreaming.`
