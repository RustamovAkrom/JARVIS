"""Everything that may be said over the connection, and nothing else.

These models are the only definition: `python -m core.ipc.rust` writes the Rust
types from them. Commands are what a person can do in a window. None of them
runs a tool, and none may be added that does; what the model wants to do goes
through core/tool_gateway inside the core. `question.approve` answers one
question that the core asked and showed; it cannot name an action.

A higher MINOR only adds. A change that breaks an older side raises MAJOR.
"""

from __future__ import annotations

from typing import Annotated, Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from core.expression import Doing, Mood

MAJOR = 1
MINOR = 18

Short = Annotated[str, StringConstraints(max_length=200)]
Text = Annotated[str, StringConstraints(max_length=100_000)]

State = Literal["sleeping", "listening", "thinking", "speaking", "locked"]
Role = Literal["you", "assistant"]
Severity = Literal["info", "warning", "error"]
PanelLevel = Literal["normal", "warning", "critical"]
SettingKind = Literal[
    "toggle",
    "choice",
    "text",
    "long",
    "secret",
    "action",
    "folder",
    "squares",
    "swatches",
]
ShapeKind = Literal["box", "pill", "ellipse", "polygon", "line", "arrow", "text"]
Tone = Literal["plain", "accent", "warm", "cool", "faint"]
Theme = Literal["system", "light", "dark", "contrast"]
Accent = Literal["cyan", "blue", "violet", "green", "orange", "pink"]
Surface = Literal["glass", "solid"]
Corners = Literal["round", "soft", "square"]
Tint = Literal["neutral", "accent", "warm", "cool"]
MarkKind = Literal["text", "outline", "circle", "underline", "arrow"]
MarkColor = Literal["red", "orange", "yellow", "green", "blue", "white"]
MarkSize = Literal["small", "normal", "large"]
Playing = Literal["preparing", "playing", "paused", "finished"]
LessonAct = Literal[
    "previous", "next", "pause", "resume", "repeat", "simpler", "deeper", "close"
]
RecordPage = Literal["chats", "tasks", "reminders", "activity"]
WindowsAct = Literal["arrange", "close", "show", "tour"]
Trial = Literal["microphone", "voice"]
CopiedAct = Literal["fix", "shorten", "translate", "explain", "reply"]
GroupMark = Literal["none", "on", "off", "problem"]
RecordMark = Literal["none", "running", "waiting", "done", "warning", "failed"]
KeyUse = Literal["needed", "optional", "none"]
Updates = Literal["install", "tell", "off"]
Danger = Literal["low", "medium", "high", "destructive", "privileged"]
ErrorCode = Literal[
    "bad_message", "unknown_command", "not_ready", "not_found", "locked", "failed"
]


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    type: ClassVar[str]


# ── the first message on a connection ────────────────────────────────────────


class Hello(Message):
    """Sent first by the interface. The secret came over the core's stdin."""

    type = "hello"
    major: int
    minor: int
    secret: Short
    client: Short


# ── commands: interface to core ──────────────────────────────────────────────


class Send(Message):
    """Say something in a chat, the open one when none is named."""

    type = "conversation.send"
    text: Annotated[str, StringConstraints(min_length=1, max_length=100_000)]
    chat_id: Short | None = None


class NewChat(Message):
    type = "conversation.new"


class OpenChat(Message):
    type = "conversation.open"
    chat_id: Short


class Interrupt(Message):
    """Stop speaking and drop the rest of the answer."""

    type = "assistant.interrupt"


class StopEverything(Message):
    """Stop speaking, every task and what may run without a question."""

    type = "assistant.stop_everything"


class Wake(Message):
    """Switch between awake and asleep, as the wake word does."""

    type = "assistant.wake"


class SetMuted(Message):
    type = "assistant.mute"
    muted: bool


class Shutdown(Message):
    type = "assistant.shutdown"


class CancelQuestion(Message):
    """Refuse a waiting action."""

    type = "question.cancel"
    id: Short


class ApproveQuestion(Message):
    """The person pressed the button under this question. Good for one question:
    both values come from its `question` event and are used up by the answer."""

    type = "question.approve"
    id: Short
    nonce: Short
    lasting: bool  # and do not ask again until the computer is locked


class EndTrust(Message):
    """Everything asks again."""

    type = "trust.end"


class ClosePanel(Message):
    """The person closed a panel; it needs no more updates."""

    type = "panel.close"
    key: Short


class ControlLesson(Message):
    """A button of the lesson window."""

    type = "lesson.control"
    act: LessonAct


class GoToStep(Message):
    """The person chose a step of the lesson, from 1."""

    type = "lesson.go"
    number: int


class OpenSettings(Message):
    """Ask for the list of settings."""

    type = "settings.open"


class ChangeSetting(Message):
    """Give one setting of that list a value, or press its button.

    It can name nothing that is not in the list, see jarvis_core/settings.py.
    An empty value removes a secret.
    """

    type = "settings.change"
    id: Short
    value: Text


class OpenSetup(Message):
    """Ask for the first start, in this language. The answer is `setup.shown`."""

    type = "setup.open"
    language: Short


class CheckModel(Message):
    """Try this model. The answer is `setup.checked`. An empty name leaves the
    choice of the model to JARVIS."""

    type = "setup.check"
    model: Short
    key: Annotated[str, StringConstraints(max_length=1000), Field(repr=False)]
    address: Annotated[str, StringConstraints(max_length=500)]
    name: Short


class FinishSetup(Message):
    """Keep what was chosen. The model has to be the one that was checked last.
    The answer is `setup.kept`. Once JARVIS is set up only the model counts."""

    type = "setup.finish"
    model: Short
    key: Annotated[str, StringConstraints(max_length=1000), Field(repr=False)]
    address: Annotated[str, StringConstraints(max_length=500)]
    name: Short
    language: Short
    country: Short
    system: Short
    control: Short
    agreed: bool
    consent: bool
    confirmed: bool = False  # what `SetupControl.confirm` says, when it says something
    microphone: Short = ""  # "" is the one of the system
    voice: Short = ""  # "" leaves it as it is
    skills: list[Short] | None = None  # the ones that are on; None leaves all as they are


class TryMicrophone(Message):
    """Listen to it for some seconds: `level` tells how loud it is meanwhile, and
    `setup.told` how it was. Nothing is kept or sent."""

    type = "setup.microphone"
    name: Short


class HearVoice(Message):
    """Say a sentence with this voice. The answer is `setup.told`."""

    type = "setup.voice"
    voice: Short


class OpenRecords(Message):
    """Show one list, and in it all of one record unless `id` is "". It is sent
    again whenever it changes, until `records.close`."""

    type = "records.open"
    page: RecordPage
    id: Short


class CloseRecords(Message):
    type = "records.close"


class ActOnRecord(Message):
    """Press a button that the list has now, see jarvis_core/records.py. `id` is
    the record, or "" for a button of the whole list."""

    type = "records.act"
    page: RecordPage
    id: Short
    act: Short
    text: Annotated[str, StringConstraints(max_length=20_000)]
    when: Short


class WorkOnCopied(Message):
    """Do this with a text that the person copied. The answer is a `content`."""

    type = "copied.work"
    act: CopiedAct
    text: Annotated[str, StringConstraints(min_length=1, max_length=20_000)]


class GiveFiles(Message):
    """The person gave JARVIS these files, with what is to be done with them or
    without a word."""

    type = "files.give"
    paths: Annotated[list[Text], Field(min_length=1, max_length=20)]
    text: Text


# ── events: core to interface ────────────────────────────────────────────────


class ChatInfo(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    id: Short
    title: Text
    updated: Short


class Line(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    role: Role
    text: Text


class Look(BaseModel):
    """How the person wants the windows to look."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    theme: Theme
    accent: Accent
    scale: int  # percent of the size the system asks for
    folds: bool  # into the orb when it has not been used for a while
    surface: Surface
    density: int  # of the glass, in percent
    corners: Corners
    tint: Tint
    sounds: bool
    offers: bool  # what can be done with a text that was just copied


class Snapshot(Message):
    """The whole state, first after connecting. Later events change it."""

    type = "snapshot"
    name: Short
    language: Short
    state: State
    muted: bool
    configured: bool
    chat_id: Short
    lines: list[Line]
    chats: list[ChatInfo]
    look: Look


class LookChanged(Message):
    type = "look"
    look: Look


class StateChanged(Message):
    type = "state"
    state: State


class Level(Message):
    """Loudness of the person's voice, 0 to 1. Only the newest is sent."""

    type = "level"
    value: Annotated[float, Field(ge=0, le=1)]


class Voice(Message):
    """The next moment of JARVIS's own voice: how loud it is, step by step. It is
    heard after so many milliseconds, for sound is made ready ahead."""

    type = "voice"
    levels: Annotated[list[float], Field(max_length=200)]
    step: Annotated[int, Field(ge=1, le=1000)]
    wait: Annotated[int, Field(ge=0, le=10_000)]


class DoingChanged(Message):
    """What kind of work is being done now, for the face."""

    type = "doing"
    doing: Doing


class Felt(Message):
    """How the last words or the last result feel, for the face."""

    type = "felt"
    mood: Mood


class MutedChanged(Message):
    type = "muted"
    muted: bool


class Said(Message):
    """One finished line of a conversation."""

    type = "said"
    chat_id: Short
    line: Line


class ChatOpened(Message):
    type = "chat"
    chat_id: Short
    lines: list[Line]
    chats: list[ChatInfo]


class Notice(Message):
    """Something the person may want to know: what JARVIS does, or a failure."""

    type = "notice"
    severity: Severity
    text: Text


class Content(Message):
    """A result that is longer than a sentence."""

    type = "content"
    key: Short  # a later one with the same key replaces it; may be ""
    title: Text
    text: Text


class Meter(BaseModel):
    """A share of something, 0 to 100."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    label: Text
    value: Annotated[float, Field(ge=0, le=100)]
    text: Text
    level: PanelLevel


class Curve(BaseModel):
    """Values at equal distances, drawn between `low` and `high`."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    label: Text
    text: Text
    points: Annotated[list[float], Field(max_length=2000)]
    low: float
    high: float


class Row(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    label: Text
    text: Text
    note: Text


class PanelShown(Message):
    """A live panel. The next one with the same key replaces it."""

    type = "panel"
    key: Short
    title: Text
    subtitle: Text
    meters: list[Meter]
    curves: list[Curve]
    rows: list[Row]
    source: Text


class Shape(BaseModel):
    """Part of a drawing on a sheet of 1000 by 600. `points` are x, y pairs; box,
    pill, ellipse and text have two: the upper left and the lower right corner."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    id: Short
    kind: ShapeKind
    points: Annotated[list[float], Field(max_length=60)]
    text: Text
    note: Text
    tone: Tone
    icon: Short  # the name of a small picture, or ""


class Mark(BaseModel):
    """A part of a picture, in thousandths of its width and height."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    name: Text
    left: int
    top: int
    right: int
    bottom: int


class Picture(BaseModel):
    """Somebody else's picture. Author, licence and page are always shown."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    path: Text
    title: Text
    author: Text
    license: Text
    link: Text
    width: int
    height: int
    marks: list[Mark]


class QuizQuestion(BaseModel):
    """To check oneself. The window tells what was right by itself."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    text: Text
    options: list[Text]
    right: int  # its place in the options, from 0
    why: Text


class LessonShown(Message):
    """The step of a lesson that is on now. The next one replaces it."""

    type = "lesson"
    title: Text
    playing: Playing
    number: int  # from 1; 0 while the lesson is being prepared
    count: int
    heading: Text
    text: Text
    shapes: Annotated[list[Shape], Field(max_length=200)]
    focus: list[Text]  # ids of shapes, or names of marks, that it is about
    pictures: list[Picture]  # to choose from, the best first
    searching: bool  # its picture is still being looked for
    points: list[Text]  # the same in a few words
    quiz: list[QuizQuestion]  # when the lesson is over


class LessonHidden(Message):
    """The lesson is over, also after the person closed it."""

    type = "lesson.closed"


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    value: Text
    label: Text


class Setting(BaseModel):
    """One setting. A secret has no value here, only whether it is stored."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    id: Short
    kind: SettingKind
    label: Text
    help: Text
    value: Text  # "on" or "off" for a toggle, rows of 0 and 1 for squares,
    # the name of a colour for swatches
    options: list[Choice]
    filled: bool
    confirm: Text  # ask this before the change to `confirm_value`
    confirm_value: Text  # "" means before every change


class SettingGroup(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    title: Text
    note: Text
    folded: bool
    headed: bool  # its first setting, a toggle, stands beside the title
    settings: list[Setting]
    # On a page with shelves a group with one is a card that opens; the others
    # follow below the cards. What is on the shelf "add" is shown when asked for.
    shelf: Short
    state: Text  # in words, such as "Connected"
    mark: GroupMark
    icon: Short  # a name of Lucide, or "" for the first letter of the title
    steps: list[Text]  # what to do before it works


class SettingPage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    id: Short
    title: Text
    groups: list[SettingGroup]
    shelves: list[Choice]  # none on an ordinary page


class SettingsShown(Message):
    """All settings as they are now, after asking and after every change."""

    type = "settings"
    language: Short
    pages: list[SettingPage]


class SettingsAsked(Message):
    """The person asked, in words, to see the settings."""

    type = "settings.asked"


class UpdatesWanted(Message):
    """What the window does about newer versions; it is the program that is
    replaced, so it looks for them itself. With `now` the person asked to look."""

    type = "updates"
    wanted: Updates
    now: bool


class SettingTold(Message):
    """How a change went. The new list came before this."""

    type = "settings.told"
    id: Short
    ok: bool
    text: Text


class RecordButton(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    act: Short
    label: Text
    confirm: Text  # ask this first, or ""
    takes: Text  # what to write for it, or "" when it needs no words
    when: Text  # how to write the time it needs, or ""


class Record(BaseModel):
    """One chat, task, reminder or thing that happened."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    id: Short
    title: Text
    note: Text
    mark: RecordMark
    buttons: list[RecordButton]
    opens: bool  # there is more to read, ask with `records.open`


class RecordPart(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    label: Text
    text: Text


class RecordsShown(Message):
    """One list as it is now, and all of the record that was opened in it."""

    type = "records"
    language: Short
    page: RecordPage
    records: list[Record]
    buttons: list[RecordButton]
    opened: list[Record]  # one or none
    parts: list[RecordPart]


class RecordsAsked(Message):
    """The person asked, in words, to see this list."""

    type = "records.asked"
    page: RecordPage


class WindowsAsked(Message):
    """The person asked, in words, to have JARVIS's own windows put in order, all
    of them closed, or the introduction opened."""

    type = "windows.asked"
    act: WindowsAct


class StageShown(Message):
    """Something of JARVIS fills the screen and has an orb of its own there: the
    window goes into it, and comes back out of it at the end. The middle of that
    orb and its radius are in points of the screen."""

    type = "stage"
    open: bool
    x: int
    y: int
    radius: int


class ScreenMark(BaseModel):
    """Something drawn over the screen. For text the edges are the room it stands
    in the middle of; otherwise they are the edges of what is pointed at, and the
    text is a note beside it. In points, from the corner of that screen."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    kind: MarkKind
    text: Text
    left: int
    top: int
    right: int
    bottom: int
    color: MarkColor
    size: MarkSize


class ScreenDrawn(Message):
    """All that is drawn over this screen now; it replaces what was there. Clicks
    go through it. The window takes it away after so many seconds."""

    type = "screen.drawn"
    left: int
    top: int
    right: int
    bottom: int
    marks: Annotated[list[ScreenMark], Field(max_length=12)]
    seconds: int


class RecordTold(Message):
    """How the last button went. The new list came before this."""

    type = "records.told"
    ok: bool
    text: Text


class PanelHidden(Message):
    """A panel is closed, also after the person closed it."""

    type = "panel.closed"
    key: Short


class Question(Message):
    """An action that waits for the person. Show all of it."""

    type = "question"
    id: Short
    nonce: Short
    title: Text
    detail: Text
    danger: Danger
    trust: Text  # what may be allowed until the computer is locked, or ""


class Trusted(Message):
    """What may run without a question now, after every change."""

    type = "trust"
    labels: list[Text]


class QuestionClosed(Message):
    """Answered, withdrawn or expired; it can no longer be approved."""

    type = "question.closed"
    id: Short


class Refused(Message):
    """An action that needed an approval while no interface was connected."""

    type = "refused"
    title: Text


class SetupNeeded(Message):
    """There is no usable model or key. The core waits."""

    type = "setup_needed"


class SetupModel(BaseModel):
    """A model that can be chosen, and how to get there step by step."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    id: Short
    name: Text
    note: Text
    local: bool  # runs on a computer of the person
    found: bool  # its program is open on this computer now
    key: KeyUse
    link: Text
    link_name: Text
    address: Text  # to be typed, beginning with this; "" where it is known
    steps: list[Text]
    copy_text: Text  # a command of the steps, to be copied, or ""
    consent: Text  # what is agreed to with it, "" where nothing leaves


class SetupTerm(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    title: Text
    text: Text


Access = Literal["yes", "asks", "no"]


class SetupRight(BaseModel):
    """One thing JARVIS could do, and whether it may with this choice."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    icon: Short
    title: Text
    text: Text
    access: Access


class SetupControl(BaseModel):
    """`confirm` is what has to be ticked for this choice; "" when nothing."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    value: Short
    label: Text
    help: Text
    rights: list[SetupRight]
    confirm: Text


class SetupSkill(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    id: Short
    title: Text
    text: Text
    icon: Short
    on: bool


class SetupSkills(BaseModel):
    """Skills that belong together."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    title: Text
    text: Text
    skills: list[SetupSkill]


class SetupShown(Message):
    """All of the first start, in one language. What was found out about this
    computer is chosen already."""

    type = "setup.shown"
    only_model: bool  # JARVIS is set up; another model is wanted
    language: Short
    languages: list[Choice]
    country: Short
    system: Short
    systems: list[Choice]
    models: list[SetupModel]
    terms: list[SetupTerm]
    agree: Text
    controls: list[SetupControl]
    microphones: list[Choice]
    microphone: Short
    voices: list[Choice]  # the label says what it sounds like; for Gemini only
    voice: Short
    skills: list[SetupSkills]


class SetupTold(Message):
    """How a microphone or a voice was that was tried."""

    type = "setup.told"
    what: Trial
    ok: bool
    text: Text


class SetupChecked(Message):
    type = "setup.checked"
    ok: bool
    text: Text
    models: list[Text]
    name: Short
    warning: Text


class SetupKept(Message):
    """With `ok` JARVIS starts; the next `snapshot` says that it is there."""

    type = "setup.kept"
    ok: bool
    text: Text


class Closing(Message):
    type = "closing"


COMMANDS: tuple[type[Message], ...] = (
    Send,
    NewChat,
    OpenChat,
    Interrupt,
    StopEverything,
    Wake,
    SetMuted,
    Shutdown,
    CancelQuestion,
    ApproveQuestion,
    EndTrust,
    ClosePanel,
    ControlLesson,
    GoToStep,
    OpenSettings,
    ChangeSetting,
    OpenRecords,
    CloseRecords,
    ActOnRecord,
    WorkOnCopied,
    GiveFiles,
    OpenSetup,
    CheckModel,
    FinishSetup,
    TryMicrophone,
    HearVoice,
)
EVENTS: tuple[type[Message], ...] = (
    Snapshot,
    StateChanged,
    Level,
    Voice,
    DoingChanged,
    Felt,
    MutedChanged,
    Said,
    ChatOpened,
    Notice,
    Content,
    PanelShown,
    PanelHidden,
    LessonShown,
    LookChanged,
    LessonHidden,
    SettingsShown,
    SettingTold,
    UpdatesWanted,
    SettingsAsked,
    RecordsShown,
    RecordsAsked,
    WindowsAsked,
    StageShown,
    ScreenDrawn,
    RecordTold,
    Question,
    QuestionClosed,
    Trusted,
    Refused,
    SetupNeeded,
    SetupShown,
    SetupChecked,
    SetupTold,
    SetupKept,
    Closing,
)


class Envelope(BaseModel):
    """What every frame holds. `id` joins an answer to its command; `seq` counts
    events, so a gap can be noticed."""

    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["command", "ok", "error", "event"]
    type: Short = ""
    id: int = 0
    seq: int = 0
    payload: dict[str, Any] = {}


class Problem(BaseModel):
    """The payload of an "error"."""

    model_config = ConfigDict(extra="forbid", strict=True)
    code: ErrorCode
    message: Text
