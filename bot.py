"""부모님용 아이디/비밀번호 알림 텔레그램 봇.

사이트 이름을 보내면 가장 비슷한 사이트의 아이디와 비밀번호를 알려준다.
아래 메뉴 버튼으로 등록/수정/삭제/목록 보기를 할 수 있다.
"""

import asyncio
import warnings
import html
import logging
import os
import sys

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    Update,
)
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    ApplicationHandlerStop,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    TypeHandler,
    filters,
)

import search
from storage import Entry, Storage, StorageMismatch

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("pwbot")
# 버튼 대화는 사용자별로 하나만 진행하므로 per_message 경고는 무시한다
warnings.filterwarnings("ignore", message=".*per_message.*")

BTN_ADD = "➕ 등록"
BTN_EDIT = "✏️ 수정"
BTN_DELETE = "🗑 삭제"
BTN_LIST = "📋 목록"
BTN_CANCEL = "❌ 취소"
BTN_SKIP = "⏭ 모름 (나중에 입력)"
MENU = ReplyKeyboardMarkup(
    [[KeyboardButton(BTN_ADD), KeyboardButton(BTN_EDIT)], [KeyboardButton(BTN_DELETE), KeyboardButton(BTN_LIST)]],
    resize_keyboard=True,
    is_persistent=True,
    input_field_placeholder="사이트 이름을 입력하세요",
)
MENU_FILTER = filters.Text([BTN_ADD, BTN_EDIT, BTN_DELETE, BTN_LIST])
# 버튼 말고 직접 쳐도 멈출 수 있게
CANCEL_FILTER = filters.Text([BTN_CANCEL, "취소", "그만", "그만할래", "안할래", "처음으로"])
PLAIN_TEXT = filters.TEXT & ~filters.COMMAND & ~MENU_FILTER & ~CANCEL_FILTER
# 등록 중 매 단계에 보이는 버튼: 기억이 안 나면 건너뛰고, 그만두고 싶으면 취소
CANCEL_KB = ReplyKeyboardMarkup([[BTN_CANCEL]], resize_keyboard=True, is_persistent=True)
STEP_KB = ReplyKeyboardMarkup([[BTN_SKIP], [BTN_CANCEL]], resize_keyboard=True, is_persistent=True)

FIELD_LABELS = {"name": "사이트 이름", "username": "아이디", "password": "비밀번호", "memo": "메모"}
SKIP_WORDS = {"없음", "없어", "-", "/skip", "모름", "몰라", "기억안남", "기억 안 나", BTN_SKIP}
MISSING = "(아직 없음 — ✏️ 수정으로 채울 수 있어요)"

(
    ADD_NAME,
    ADD_USER,
    ADD_PW,
    ADD_MEMO,
    EDIT_QUERY,
    EDIT_PICK,
    EDIT_FIELD,
    EDIT_VALUE,
    DEL_QUERY,
    DEL_PICK,
    DEL_CONFIRM,
) = range(11)


# ---------- 공용 도우미 ----------

def store(context: ContextTypes.DEFAULT_TYPE) -> Storage:
    return context.bot_data["storage"]


def format_entry(e: Entry) -> str:
    lines = [
        f"🔐 <b>{html.escape(e.name)}</b>",
        f"아이디: <code>{html.escape(e.username)}</code>" if e.username else f"아이디: {MISSING}",
        f"비밀번호: <code>{html.escape(e.password)}</code>" if e.password else f"비밀번호: {MISSING}",
    ]
    if e.memo:
        lines.append(f"메모: {html.escape(e.memo)}")
    lines.append("\n(글자를 누르면 복사돼요)")
    return "\n".join(lines)


def pick_keyboard(results: list[tuple[float, Entry]], prefix: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(e.name, callback_data=f"{prefix}:{e.id}")] for _, e in results]
    )


async def delete_later(context: ContextTypes.DEFAULT_TYPE, chat_id: int, message_id: int) -> None:
    seconds = context.bot_data["auto_delete"]
    if seconds <= 0:
        return

    async def _job():
        await asyncio.sleep(seconds)
        try:
            await context.bot.delete_message(chat_id, message_id)
        except Exception:  # 이미 지워졌거나 권한 없음
            pass

    context.application.create_task(_job())


async def send_secret(update: Update, context: ContextTypes.DEFAULT_TYPE, e: Entry) -> None:
    text = format_entry(e)
    seconds = context.bot_data["auto_delete"]
    if seconds > 0:
        text += f"\n⏱ 이 메시지는 {seconds}초 뒤에 지워져요."
    msg = await update.effective_chat.send_message(text, parse_mode=ParseMode.HTML, reply_markup=MENU)
    await delete_later(context, msg.chat_id, msg.message_id)


async def hide_user_message(update: Update) -> None:
    """비밀번호가 담긴 사용자 메시지를 대화창에서 지운다 (실패해도 무시)."""
    try:
        await update.message.delete()
    except Exception:
        pass


# ---------- 기본 명령 ----------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "안녕하세요! 🙂\n\n"
        "궁금한 <b>사이트 이름</b>을 그냥 보내주세요.\n"
        "예) 네이버, 카카오, 국민은행\n\n"
        "새 사이트는 아래 <b>➕ 등록</b> 버튼으로 추가할 수 있어요.",
        parse_mode=ParseMode.HTML,
        reply_markup=MENU,
    )


async def myid(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(f"당신의 텔레그램 ID: {update.effective_user.id}")


async def gate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """허용 목록에 없는 사용자는 여기서 막는다. 허용 목록이 비어 있으면 아무도 못 쓴다."""
    user = update.effective_user
    if user and user.id in context.bot_data["allowed_ids"]:
        return
    if user and update.message and await try_claim_invite(update, context):
        return
    if update.message:
        await update.message.reply_text(
            f"이 봇은 등록된 사람만 쓸 수 있어요.\n당신의 텔레그램 ID: {user.id if user else '?'}"
        )
    elif update.callback_query:
        await update.callback_query.answer()
    raise ApplicationHandlerStop


async def try_claim_invite(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """주인이 아직 없으면 '시작'을 누른 첫 사람을 주인으로 등록한다.
    초대 링크(t.me/봇이름?start=초대코드)로 들어와도 되고, 봇을 검색해서 그냥 '시작'을 눌러도 된다."""
    code = context.bot_data["invite_code"]
    st = store(context)
    if not code or st.invite_used() or update.message.text not in ("/start", f"/start {code}"):
        return False
    uid = update.effective_user.id
    st.claim_invite(uid)
    context.bot_data["allowed_ids"].add(uid)
    context.bot_data["family_filter"].add_user_ids(uid)
    log.info("첫 시작으로 사용자 %s 등록", uid)
    await update.message.reply_text("✅ 등록됐어요! 이제 이 봇은 당신만 쓸 수 있어요.")
    return True


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    await update.effective_chat.send_message("취소했어요. 저장된 건 없어요.", reply_markup=MENU)
    return ConversationHandler.END


# ---------- 찾기 ----------

async def lookup(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.message.text.strip()
    results = search.find(query, store(context).all())
    if not results:
        await update.message.reply_text(
            f"'{query}' 이름의 사이트를 못 찾았어요. 😥\n"
            f"{BTN_ADD} 버튼으로 먼저 등록해 주세요.",
            reply_markup=MENU,
        )
        return
    if search.is_confident(results):
        await send_secret(update, context, results[0][1])
        return
    await update.message.reply_text(
        "어느 사이트인가요? 눌러주세요 👇", reply_markup=pick_keyboard(results, "show")
    )


async def show_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    e = store(context).get(int(q.data.split(":", 1)[1]))
    if not e:
        await q.edit_message_text("이미 삭제된 사이트예요.")
        return
    await q.message.delete()
    await send_secret(update, context, e)


async def list_all(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    entries = store(context).all()
    if not entries:
        await update.message.reply_text(f"아직 등록된 사이트가 없어요. {BTN_ADD} 를 눌러 추가하세요.", reply_markup=MENU)
        return ConversationHandler.END
    # 인라인 버튼은 메시지당 100개까지
    for i in range(0, len(entries), 90):
        chunk = entries[i : i + 90]
        await update.message.reply_text(
            f"등록된 사이트 {len(entries)}개 (눌러서 보기)" if i == 0 else "(계속)",
            reply_markup=pick_keyboard([(1.0, e) for e in chunk], "show"),
        )
    return ConversationHandler.END


def skip_or(text: str) -> str:
    """'모름'/'없음'/건너뛰기 버튼이면 빈 값, 아니면 입력값."""
    text = text.strip()
    return "" if text.lower() in SKIP_WORDS else text


# ---------- 등록 ----------

async def add_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    await update.message.reply_text(
        "새 사이트를 등록할게요.\n\n1️⃣ <b>사이트 이름</b>을 입력하세요.\n"
        "여러 이름으로 찾고 싶으면 쉼표로 구분하세요. 예) 네이버, naver\n\n"
        f"그만두려면 아래 <b>{BTN_CANCEL}</b> 를 누르세요.",
        parse_mode=ParseMode.HTML,
        reply_markup=CANCEL_KB,
    )
    return ADD_NAME


async def add_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    name = update.message.text.strip()
    context.user_data["name"] = name
    same = [e for s, e in search.find(name, store(context).all()) if s == 1.0]
    warn = f"\n(⚠️ '{same[0].name}' 이(가) 이미 있어요. 고치려면 취소 후 {BTN_EDIT} 를 쓰세요.)" if same else ""
    await update.message.reply_text(
        f"2️⃣ <b>아이디</b>를 입력하세요.\n기억이 안 나면 <b>{BTN_SKIP}</b> 를 누르세요.{html.escape(warn)}",
        parse_mode=ParseMode.HTML,
        reply_markup=STEP_KB,
    )
    return ADD_USER


async def add_user(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["username"] = skip_or(update.message.text)
    await update.message.reply_text(
        f"3️⃣ <b>비밀번호</b>를 입력하세요.\n기억이 안 나면 <b>{BTN_SKIP}</b> 를 누르세요.",
        parse_mode=ParseMode.HTML,
        reply_markup=STEP_KB,
    )
    return ADD_PW


async def add_pw(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["password"] = skip_or(update.message.text)
    if context.user_data["password"]:
        await hide_user_message(update)
    await update.effective_chat.send_message(
        f"4️⃣ <b>메모</b>가 있으면 입력하세요. (예: 공인인증서 비번은 따로)\n없으면 <b>{BTN_SKIP}</b> 를 누르세요.",
        parse_mode=ParseMode.HTML,
        reply_markup=STEP_KB,
    )
    return ADD_MEMO


async def add_memo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    memo = skip_or(update.message.text)
    d = context.user_data
    entry_id = store(context).add(d["name"], d["username"], d["password"], memo)
    done = "✅ 저장했어요!"
    if not d["username"] or not d["password"]:
        done += f"\n빈 칸은 생각나면 {BTN_EDIT} 버튼으로 채워 주세요."
    context.user_data.clear()
    await update.message.reply_text(done, reply_markup=MENU)
    await send_secret(update, context, store(context).get(entry_id))
    return ConversationHandler.END


# ---------- 수정 / 삭제 공통: 사이트 고르기 ----------

async def ask_site(update: Update, what: str) -> None:
    await update.message.reply_text(
        f"{what}할 <b>사이트 이름</b>을 입력하세요.",
        parse_mode=ParseMode.HTML,
        reply_markup=CANCEL_KB,
    )


async def choose_site(update: Update, context: ContextTypes.DEFAULT_TYPE, next_state: int, retry_state: int) -> int:
    results = search.find(update.message.text.strip(), store(context).all())
    if not results:
        await update.message.reply_text(f"비슷한 사이트가 없어요. 다시 입력하거나 {BTN_CANCEL} 를 누르세요.")
        return retry_state
    await update.message.reply_text("이 중에서 골라주세요 👇", reply_markup=pick_keyboard(results, "pick"))
    return next_state


# ---------- 수정 ----------

async def edit_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    await ask_site(update, "수정")
    return EDIT_QUERY


async def edit_query(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await choose_site(update, context, EDIT_PICK, EDIT_QUERY)


async def edit_pick(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    e = store(context).get(int(q.data.split(":", 1)[1]))
    if not e:
        await q.edit_message_text("이미 삭제된 사이트예요.")
        return ConversationHandler.END
    context.user_data["entry_id"] = e.id
    buttons = [[InlineKeyboardButton(label, callback_data=f"field:{f}")] for f, label in FIELD_LABELS.items()]
    await q.edit_message_text(
        f"<b>{html.escape(e.name)}</b> 의 무엇을 바꿀까요?",
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup(buttons),
    )
    return EDIT_FIELD


async def edit_field(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    field = q.data.split(":", 1)[1]
    context.user_data["field"] = field
    extra = "" if field == "name" else f"\n(비워 두려면 '{BTN_SKIP}' 또는 '없음')"
    await q.edit_message_text(f"새 <b>{FIELD_LABELS[field]}</b>을(를) 입력하세요.{extra}", parse_mode=ParseMode.HTML)
    return EDIT_VALUE


async def edit_value(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    field = context.user_data["field"]
    entry_id = context.user_data["entry_id"]
    value = update.message.text.strip()
    if field in ("username", "password", "memo"):
        value = skip_or(value)
    elif value in SKIP_WORDS:  # 사이트 이름은 비워둘 수 없다
        await update.message.reply_text("사이트 이름은 꼭 필요해요. 다시 입력하거나 취소를 누르세요.")
        return EDIT_VALUE
    if field == "password" and value:
        await hide_user_message(update)
    store(context).update(entry_id, field, value)
    context.user_data.clear()
    await update.effective_chat.send_message("✅ 바꿨어요!", reply_markup=MENU)
    await send_secret(update, context, store(context).get(entry_id))
    return ConversationHandler.END


# ---------- 삭제 ----------

async def del_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    await ask_site(update, "삭제")
    return DEL_QUERY


async def del_query(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await choose_site(update, context, DEL_PICK, DEL_QUERY)


async def del_pick(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    e = store(context).get(int(q.data.split(":", 1)[1]))
    if not e:
        await q.edit_message_text("이미 삭제된 사이트예요.")
        return ConversationHandler.END
    context.user_data["entry_id"] = e.id
    await q.edit_message_text(
        f"정말 <b>{html.escape(e.name)}</b> 을(를) 삭제할까요?",
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup(
            [[InlineKeyboardButton("네, 삭제", callback_data="confirm:yes"),
              InlineKeyboardButton("아니요", callback_data="confirm:no")]]
        ),
    )
    return DEL_CONFIRM


async def del_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    if q.data == "confirm:yes":
        store(context).delete(context.user_data["entry_id"])
        await q.edit_message_text("🗑 삭제했어요.")
    else:
        await q.edit_message_text("삭제하지 않았어요.")
    context.user_data.clear()
    await update.effective_chat.send_message("무엇을 도와드릴까요?", reply_markup=MENU)
    return ConversationHandler.END


# ---------- 조립 ----------

async def menu_router(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """대화 도중에 메뉴 버튼을 누르면 하던 일을 버리고 그 메뉴로 간다."""
    return await {
        BTN_ADD: add_start,
        BTN_EDIT: edit_start,
        BTN_DELETE: del_start,
        BTN_LIST: list_all,
    }[update.message.text](update, context)


def build_app(
    token: str, storage: Storage, allowed_ids: set[int], auto_delete: int, invite_code: str = ""
) -> Application:
    app = Application.builder().token(token).build()
    app.bot_data["storage"] = storage
    app.bot_data["auto_delete"] = auto_delete

    app.bot_data["allowed_ids"] = set(allowed_ids) | storage.users()
    app.bot_data["invite_code"] = invite_code
    family = filters.User(user_id=app.bot_data["allowed_ids"], allow_empty=False)
    app.bot_data["family_filter"] = family

    # 가장 먼저 실행되어 허용되지 않은 사람의 모든 요청(버튼 포함)을 막는다
    app.add_handler(TypeHandler(Update, gate), group=-1)
    app.add_handler(CommandHandler("myid", myid))

    conv = ConversationHandler(
        entry_points=[
            CommandHandler("add", add_start, filters=family),
            CommandHandler("edit", edit_start, filters=family),
            CommandHandler("delete", del_start, filters=family),
            MessageHandler(family & MENU_FILTER, menu_router),
        ],
        states={
            ADD_NAME: [MessageHandler(PLAIN_TEXT, add_name)],
            ADD_USER: [MessageHandler(PLAIN_TEXT, add_user)],
            ADD_PW: [MessageHandler(PLAIN_TEXT, add_pw)],
            ADD_MEMO: [MessageHandler(PLAIN_TEXT, add_memo), CommandHandler("skip", add_memo)],
            EDIT_QUERY: [MessageHandler(PLAIN_TEXT, edit_query)],
            EDIT_PICK: [CallbackQueryHandler(edit_pick, pattern=r"^pick:\d+$")],
            EDIT_FIELD: [CallbackQueryHandler(edit_field, pattern=r"^field:\w+$")],
            EDIT_VALUE: [MessageHandler(PLAIN_TEXT, edit_value)],
            DEL_QUERY: [MessageHandler(PLAIN_TEXT, del_query)],
            DEL_PICK: [CallbackQueryHandler(del_pick, pattern=r"^pick:\d+$")],
            DEL_CONFIRM: [CallbackQueryHandler(del_confirm, pattern=r"^confirm:(yes|no)$")],
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
            MessageHandler(CANCEL_FILTER, cancel),
            MessageHandler(MENU_FILTER, menu_router),
        ],
        allow_reentry=True,
    )
    app.add_handler(conv)
    app.add_handler(CommandHandler(["start", "help"], start, filters=family))
    app.add_handler(CallbackQueryHandler(show_callback, pattern=r"^show:\d+$"))
    app.add_handler(MessageHandler(family & PLAIN_TEXT, lookup))
    return app


def load_env_file(path: str) -> None:
    """KEY=VALUE 형식의 설정 파일을 읽어 환경변수로 넣는다 (파일 값이 우선)."""
    if not os.path.exists(path):
        sys.exit(f"설정 파일이 없어요: {path}")
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ[k.strip()] = v.strip().strip('"').strip("'")


def main() -> None:
    if "--genkey" in sys.argv:
        from cryptography.fernet import Fernet

        print(Fernet.generate_key().decode())
        return

    # python bot.py mom.env  처럼 설정 파일을 지정하면 봇을 여러 개(엄마용/아빠용) 따로 돌릴 수 있다
    env_files = [a for a in sys.argv[1:] if not a.startswith("-")]
    for path in env_files:
        load_env_file(path)

    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    key = os.environ.get("SECRET_KEY")
    if not token or not key:
        sys.exit("TELEGRAM_BOT_TOKEN 과 SECRET_KEY 환경변수를 설정하세요. (.env.example 참고)")

    allowed = {int(x) for x in os.environ.get("ALLOWED_USER_IDS", "").replace(" ", "").split(",") if x}
    invite_code = os.environ.get("INVITE_CODE", "")

    try:
        storage = Storage(os.environ.get("DB_PATH", "passwords.db"), key)
        storage.bind_owner(token.split(":", 1)[0])
    except StorageMismatch as e:
        sys.exit(f"시작 실패: {e}")
    auto_delete = int(os.environ.get("AUTO_DELETE_SECONDS", "0"))
    app = build_app(token, storage, allowed, auto_delete, invite_code)
    if not app.bot_data["allowed_ids"]:
        if invite_code and not storage.invite_used():
            log.info("아직 주인이 없어요. 초대 링크(t.me/봇이름?start=%s)를 눌러 등록하세요.", invite_code)
        else:
            log.warning("쓸 수 있는 사람이 없어요. ALLOWED_USER_IDS 를 설정하세요.")
    log.info("봇 시작")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
