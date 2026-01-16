import logging
import os
import urllib.parse
import random
import traceback
import requests
import asyncio
from io import BytesIO
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder, 
    ContextTypes, 
    MessageHandler, 
    filters, 
    CommandHandler, 
    CallbackQueryHandler, 
    ConversationHandler
)
from openai import OpenAI
import fal_client

# إعداد التسجيل (Logging)
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# توكن البوت
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "7561603759:AAHSrQ-hQvvKBJOCLddcXS1ajBI3AaJ9uds")
FAL_KEY = os.getenv("FAL_API_KEY", "YOUR_FAL_API_KEY_HERE")

# إعداد العملاء
ai_client = OpenAI()
os.environ["FAL_KEY"] = FAL_KEY

# الأنماط والمقاسات
STYLES = {
    "realistic": "واقعي فائق الجودة",
    "anime": "أنمي احترافي",
    "cinematic": "سينمائي مذهل",
    "typography": "نصوص وتصميم جرافيك",
    "3d_render": "رسم ثلاثي الأبعاد"
}

SIZES = {
    "1:1": {"name": "مربع (1:1)", "w": 1024, "h": 1024},
    "16:9": {"name": "عرضي (16:9)", "w": 1280, "h": 720},
    "9:16": {"name": "طولي (9:16)", "w": 720, "h": 1280},
    "4:3": {"name": "كلاسيكي (4:3)", "w": 1024, "h": 768}
}

# حالات المحادثة
CHOOSING_STYLE, CHOOSING_SIZE = range(2)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """بداية البوت."""
    await update.message.reply_text(
        "مرحباً بك في بوت المصمم الذكي المطور! 🚀🎨\n\n"
        "أرسل وصف الصورة الآن للبدء:"
    )
    return ConversationHandler.END

async def handle_initial_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """يستقبل الوصف الأول ويبدأ المحادثة."""
    user_text = update.message.text
    if not user_text or user_text.startswith('/'):
        return ConversationHandler.END

    context.user_data["prompt"] = user_text

    keyboard = [
        [InlineKeyboardButton(STYLES["realistic"], callback_data="style_realistic"),
         InlineKeyboardButton(STYLES["cinematic"], callback_data="style_cinematic")],
        [InlineKeyboardButton(STYLES["anime"], callback_data="style_anime"),
         InlineKeyboardButton(STYLES["3d_render"], callback_data="style_3d_render")],
        [InlineKeyboardButton(STYLES["typography"], callback_data="style_typography")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        f"✅ تم استلام الوصف: \"{user_text}\"\n\nالآن اختر الأسلوب الفني:",
        reply_markup=reply_markup
    )
    return CHOOSING_STYLE

async def style_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    style_key = query.data.replace("style_", "")
    context.user_data["style"] = style_key

    keyboard = [
        [InlineKeyboardButton(SIZES["1:1"]["name"], callback_data="size_1:1"),
         InlineKeyboardButton(SIZES["16:9"]["name"], callback_data="size_16:9")],
        [InlineKeyboardButton(SIZES["9:16"]["name"], callback_data="size_9:16"),
         InlineKeyboardButton(SIZES["4:3"]["name"], callback_data="size_4:3")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text("📏 اختر مقاس الصورة المطلوب للبدء في التصميم:", reply_markup=reply_markup)
    return CHOOSING_SIZE

async def size_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    size_key = query.data.replace("size_", "")
    context.user_data["size"] = size_key
    
    # الانتقال مباشرة للتصميم بعد اختيار المقاس
    return await finalize_and_generate(update, context)

async def improve_prompt_with_ai(data):
    style_desc = STYLES[data['style']]
    prompt = data['prompt']
    
    system_prompt = (
        "You are a world-class AI image prompt engineer for FLUX 1.1 [pro]. "
        "Focus on perfectly rendered human faces and hands. "
        f"Style: {style_desc}. "
        "Respond ONLY with the improved English prompt."
    )

    try:
        response = ai_client.chat.completions.create(
            model="gpt-4.1-mini",
            messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": prompt}],
            max_tokens=400
        )
        return response.choices[0].message.content.strip()
    except:
        return prompt

async def finalize_and_generate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = context.user_data
    
    if update.callback_query:
        msg = await update.callback_query.edit_message_text("🤖 جاري معالجة طلبك وتوليد الصورة...")
        chat_id = update.callback_query.message.chat_id
    else:
        msg = await update.message.reply_text("🤖 جاري معالجة طلبك وتوليد الصورة...")
        chat_id = update.message.chat_id

    try:
        enhanced_prompt = await improve_prompt_with_ai(data)
        size = SIZES[data['size']]
        
        result = await fal_client.subscribe(
            "fal-ai/flux-pro/v1.1",
            arguments={"prompt": enhanced_prompt, "width": size['w'], "height": size['h']}
        )
        
        image_url = result["images"][0]["url"]
        response = requests.get(image_url, timeout=60)
        
        if response.status_code == 200:
            await context.bot.send_photo(
                chat_id=chat_id,
                photo=BytesIO(response.content),
                caption=f"✨ تم التصميم بنجاح!\n📏 المقاس: {data['size']}\n🎭 النمط: {STYLES[data['style']]}"
            )
            await msg.delete()
        else:
            await msg.edit_text("❌ فشل تحميل الصورة.")

    except Exception as e:
        await msg.edit_text(f"⚠️ حدث خطأ: {str(e)}")
    
    context.user_data.clear()
    return ConversationHandler.END

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("❌ تم إلغاء العملية.")
    return ConversationHandler.END

if __name__ == '__main__':
    application = ApplicationBuilder().token(TOKEN).build()
    
    conv_handler = ConversationHandler(
        entry_points=[MessageHandler(filters.TEXT & (~filters.COMMAND), handle_initial_prompt)],
        states={
            CHOOSING_STYLE: [CallbackQueryHandler(style_callback, pattern="^style_")],
            CHOOSING_SIZE: [CallbackQueryHandler(size_callback, pattern="^size_")],
        },
        fallbacks=[CommandHandler('cancel', cancel), CommandHandler('start', start)],
        allow_reentry=True
    )
    
    application.add_handler(CommandHandler('start', start))
    application.add_handler(conv_handler)
    
    print("🚀 البوت v6 (المبسط) يعمل الآن...")
    application.run_polling(drop_pending_updates=True)
