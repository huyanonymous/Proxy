import requests
import concurrent.futures
import time
import os
import re
import io
import asyncio
import logging
from datetime import datetime
from telegram import Update, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.constants import ParseMode  # <<< SỬA LỖI Ở ĐÂY: Import từ telegram.constants
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

# --- CẤU HÌNH BOT ---
# 🔥 THAY BẰNG TOKEN MỚI BẠN VỪA TẠO LẠI TỪ @BotFather
BOT_TOKEN = "8243598839:AAEKu4EUJd0FWMnu-F_WumD2GW-B3yi5ftg" 
ADMIN_ID = 7780640154 # ID Admin của bạn

# Bật logging để theo dõi lỗi
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)

# --- SAO CHÉP TỪ SCRIPT GỐC ---
# Danh sách API proxy (giữ nguyên từ script của bạn)
PROXY_API_SOURCES = {
    "http": [
        "https://api.proxyscrape.com/v2/?request=getproxies&protocol=http&timeout=10000&country=all",
        "https://raw.githubusercontent.com/TheSpeedX/SOCKS-List/master/http.txt",
        "https://raw.githubusercontent.com/ShiftyTR/Proxy-List/master/http.txt",
    ],
    "socks4": [
        "https://raw.githubusercontent.com/TheSpeedX/SOCKS-List/master/socks4.txt",
        "https://raw.githubusercontent.com/roosterkid/openproxylist/main/socks4.txt",
        "https://api.proxyscrape.com/v2/?request=getproxies&protocol=socks4&timeout=10000&country=all"
    ],
    "socks5": [
         "https://raw.githubusercontent.com/TheSpeedX/SOCKS-List/master/socks5.txt",
        "https://raw.githubusercontent.com/hookzof/socks5_list/master/proxy.txt",
        "https://raw.githubusercontent.com/roosterkid/openproxylist/main/socks5.txt",
        "https://api.proxyscrape.com/v2/?request=getproxies&protocol=socks5&timeout=10000&country=all",
        "https://raw.githubusercontent.com/jetkai/proxy-list/master/online-proxies/txt/proxies.txt",
        "https://raw.githubusercontent.com/sunny9577/proxy-scraper/master/proxies.txt"
    ]
}

class ProxyScraper:
    """
    Lớp ProxyScraper được sửa đổi để tích hợp với Telegram Bot.
    Nó nhận 'context', 'chat_id', và 'message_id' để gửi cập nhật tiến trình.
    """
    def __init__(self, max_workers=100, context=None, chat_id=None, message_id=None):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        })
        self.timeout = 10
        self.max_workers = max(min(max_workers, 1000), 1)
        self.total_checked = 0
        self.live_count = 0
        self.total_proxies = 0
        self.live_proxies = []
        self.start_time = time.time()
        self.last_print_time = 0
        self.last_stats_html = ""
        
        # Biến dành cho bot
        self.bot_context = context
        self.bot_chat_id = chat_id
        self.bot_message_id = message_id
        self.bot_loop = asyncio.get_event_loop() if context else None

    def _update_bot_message(self, text_html: str):
        """
        Hàm nội bộ để gửi/chỉnh sửa tin nhắn Telegram một cách an toàn từ các luồng.
        """
        if self.bot_context and self.bot_message_id and self.bot_loop:
            try:
                # Lên lịch cho tác vụ coroutine trên event loop chính của bot
                asyncio.run_coroutine_threadsafe(
                    self.bot_context.bot.edit_message_text(
                        chat_id=self.bot_chat_id,
                        message_id=self.bot_message_id,
                        text=text_html,
                        parse_mode=ParseMode.HTML
                    ),
                    self.bot_loop
                )
            except Exception as e:
                # Bỏ qua lỗi (ví dụ: tin nhắn không thay đổi, rate limit)
                # logger.warning(f"Lỗi khi cập nhật tin nhắn bot: {e}")
                pass

    def clear_line(self):
        """Không cần thiết trong bot"""
        pass
    
    def print_progress(self, force=False):
        """Gửi cập nhật tiến trình đến Telegram thay vì console."""
        current_time = time.time()
        # Giảm tần suất cập nhật để tránh rate-limit của Telegram
        if not force and current_time - self.last_print_time < 0.5:
            return
            
        self.last_print_time = current_time
        elapsed = current_time - self.start_time
        percent = (self.total_checked / self.total_proxies * 100) if self.total_proxies > 0 else 0
        
        bar_length = 20
        filled_length = int(bar_length * percent // 100)
        bar = '█' * filled_length + ' ' * (bar_length - filled_length)
        
        # Tạo thông tin thống kê bằng HTML
        stats_html = (
            f"<b>ĐANG QUÉT PROXY...</b>\n\n"
            f"<code>[{bar}] {percent:.1f}%</code>\n\n"
            f"<b>Đã kiểm tra:</b> {self.total_checked}/{self.total_proxies}\n"
            f"<b>Proxy Live:</b> {self.live_count}\n"
            f"<b>Thời gian:</b> {elapsed:.1f}s\n"
            f"<b>Luồng:</b> {self.max_workers}"
        )
        
        if stats_html != self.last_stats_html:
            self.last_stats_html = stats_html
            self._update_bot_message(stats_html)
    
    def print_live_proxy(self, proxy, speed):
        """Không in từng proxy live để tránh spam bot"""
        pass
    
    def get_proxies_from_api(self, api_url):
        try:
            response = self.session.get(api_url, timeout=self.timeout)
            if response.status_code == 200:
                proxies = re.findall(r"\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}:\d{2,5}", response.text)
                return list(set(proxies))
            elif response.status_code == 429:
                time.sleep(2)
                return self.get_proxies_from_api(api_url)
        except:
            return []

    def check_proxy(self, proxy):
        test_url = "http://httpbin.org/ip"
        proxies = {
            "http": f"http://{proxy}",
            "https": f"http://{proxy}"
        }
        
        try:
            start_time = time.time()
            response = self.session.get(
                test_url,
                proxies=proxies,
                timeout=5
            )
            if response.status_code == 200:
                speed = time.time() - start_time
                return (proxy, speed)
        except:
            pass
        return None

    def process_proxy(self, proxy):
        result = self.check_proxy(proxy)
        self.total_checked += 1
        
        if result:
            proxy, speed = result
            self.live_count += 1
            self.live_proxies.append((proxy, speed))
        
        # Cập nhật tiến trình
        self.print_progress()
        return result

    def scrape_and_check(self):
        """
        Hàm chính được sửa đổi để cập nhật trạng thái cho bot.
        """
        self._update_bot_message(
            f"⚡ <b>Bắt đầu...</b>\n"
            f"Đang thu thập proxy với <b>{self.max_workers}</b> luồng..."
        )
        
        all_proxies = set()
        total_sources = sum(len(v) for v in PROXY_API_SOURCES.values())
        self._update_bot_message(
            f"🔍 Đang thu thập proxy từ <b>{total_sources}</b> nguồn...\n"
            f"Việc này có thể mất vài giây."
        )

        with concurrent.futures.ThreadPoolExecutor(max_workers=min(20, self.max_workers)) as executor:
            futures = []
            for proxy_type, api_list in PROXY_API_SOURCES.items():
                for api_url in api_list:
                    futures.append(executor.submit(self.get_proxies_from_api, api_url))
            
            for future in concurrent.futures.as_completed(futures):
                proxies = future.result()
                if proxies:
                    all_proxies.update(proxies)
        
        self.total_proxies = len(all_proxies)
        
        if self.total_proxies == 0:
            self._update_bot_message("⚠️ <b>Lỗi:</b> Không thể thu thập được bất kỳ proxy nào từ các nguồn API.")
            return []

        self._update_bot_message(
            f"🌟 Thu thập xong! Tổng: <b>{self.total_proxies}</b> proxy.\n"
            f"🔎 Bắt đầu kiểm tra..."
        )
        
        self.start_time = time.time() # Reset thời gian bắt đầu để đếm chính xác
        self.print_progress(force=True)
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = [executor.submit(self.process_proxy, proxy) for proxy in all_proxies]
            concurrent.futures.wait(futures)
        
        self.live_proxies.sort(key=lambda x: x[1])
        
        total_time = time.time() - self.start_time
        self._update_bot_message(
            f"✅ <b>Hoàn thành!</b>\n\n"
            f"Đã kiểm tra: {self.total_proxies} proxy\n"
            f"<b>Proxy Live: {self.live_count}</b>\n"
            f"Thời gian: {total_time:.2f}s\n\n"
            f"<i>Đang chuẩn bị file...</i>"
        )
        
        return [proxy for proxy, speed in self.live_proxies]

# --- HÀM XỬ LÝ CỦA BOT ---

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Gửi tin nhắn chào mừng và hiển thị bàn phím."""
    user = update.effective_user
    
    # (Tùy chọn) Bạn có thể thêm kiểm tra admin ở đây
    # if user.id != ADMIN_ID:
    #     await update.message.reply_html("Bạn không có quyền sử dụng bot này.")
    #     return
    
    keyboard = [
        ["🚀 Scrape (100 luồng)"],
        ["🚀 Scrape (250 luồng)", "🚀 Scrape (500 luồng)"],
        ["🚀 Scrape (1000 luồng)"],
    ]
    reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True, one_time_keyboard=False)
    
    await update.message.reply_html(
        rf"👋 Chào mừng, {user.mention_html()}!",
        reply_markup=reply_markup,
    )
    await update.message.reply_html(
        "Sử dụng các nút bên dưới để bắt đầu quét proxy.\n\n"
        "Bot sẽ chạy trong nền và gửi cho bạn một file <code>.txt</code> khi hoàn tất."
    )

async def scrape_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Xử lý yêu cầu quét proxy."""
    
    # (Tùy chọn) Kiểm tra admin
    # if update.effective_user.id != ADMIN_ID:
    #     await update.message.reply_html("Bạn không có quyền thực hiện hành động này.")
    #     return

    if context.user_data.get('is_running', False):
        await update.message.reply_html(
            "⏳ <b>Vui lòng chờ...</b>\n"
            "Một tác vụ quét proxy khác đang được thực hiện."
        )
        return
        
    try:
        context.user_data['is_running'] = True
        
        text = update.message.text
        match = re.search(r'\((\d+)', text)
        thread_count = int(match.group(1)) if match else 100
            
        sent_message = await update.message.reply_html(
            f"🚀 <b>Đã nhận lệnh!</b>\nBắt đầu quét với <b>{thread_count}</b> luồng...\n"
            "Vui lòng chờ trong khi bot cập nhật tiến trình tại đây."
        )
        
        scraper = ProxyScraper(
            max_workers=thread_count,
            context=context,
            chat_id=update.effective_chat.id,
            message_id=sent_message.message_id
        )
        
        logger.info(f"Bắt đầu scrape với {thread_count} luồng cho user {update.effective_user.id}")
        live_proxies_list = await asyncio.to_thread(scraper.scrape_and_check)
        
        total_live = len(live_proxies_list)
        logger.info(f"Hoàn thành scrape, tìm thấy {total_live} proxy live.")
        
        if total_live > 0:
            file_content = "\n".join(live_proxies_list)
            file_bio = io.BytesIO(file_content.encode('utf-8'))
            filename = f"{total_live}.txt"
            file_bio.name = filename
            
            await context.bot.send_document(
                chat_id=update.effective_chat.id,
                document=file_bio,
                caption=f"✅ <b>Hoàn tất!</b>\nĐây là file <code>{filename}</code> chứa <b>{total_live}</b> proxy live của bạn."
            )
            await sent_message.delete()
            
        else:
            await sent_message.edit_text(
                "ℹ️ <b>Không tìm thấy proxy live nào.</b>\n"
                "Vui lòng thử lại sau hoặc kiểm tra lại các nguồn API."
            )
            
    except Exception as e:
        logger.error(f"Lỗi nghiêm trọng trong scrape_handler: {e}", exc_info=True)
        await update.message.reply_html(
            f"🚫 <b>Đã xảy ra lỗi:</b>\n<code>{e}</code>"
        )
    finally:
        context.user_data['is_running'] = False

def main():
    """Chạy bot."""
    if BOT_TOKEN == "YOUR_BOT_TOKEN_HERE":
        print("LỖI: Vui lòng thay 'YOUR_BOT_TOKEN_HERE' bằng token bot MỚI của bạn!")
        return

    application = Application.builder().token(BOT_TOKEN).build()

    # Thêm filter chỉ cho phép ADMIN_ID tương tác (nếu bạn muốn)
    # admin_filter = filters.User(user_id=ADMIN_ID)
    # application.add_handler(CommandHandler("start", start_command, filters=admin_filter))
    # application.add_handler(MessageHandler(filters.Regex(r'🚀 Scrape') & admin_filter, scrape_handler))
    
    # Hoặc để bot ở chế độ công khai (như code gốc)
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(MessageHandler(filters.Regex(r'🚀 Scrape'), scrape_handler))

    async def help_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
         await update.message.reply_html("Vui lòng sử dụng các nút bấm bên dưới hoặc gõ <code>/start</code>.")
         
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, help_message))

    print("Bot đang chạy...")
    application.run_polling()

if __name__ == "__main__":
    main()
