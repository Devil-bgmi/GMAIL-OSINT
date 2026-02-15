#!/usr/bin/env python3
import logging
import asyncio
from datetime import datetime, timedelta
from typing import Dict, List, Optional
import re
import os
import json
import sys
import pandas as pd
from io import BytesIO

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, 
    CommandHandler, 
    MessageHandler, 
    CallbackQueryHandler, 
    filters, 
    ContextTypes
)
from telegram.error import BadRequest

# Configure logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Add current directory to path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# Import modules
try:
    from config import Config
    config = Config()
    config.validate()
    print("✅ Configuration loaded")
except ImportError as e:
    print(f"❌ Missing config.py: {e}")
    sys.exit(1)

try:
    from database import Database
    db = Database(config.DATABASE_URL)
    print("✅ Database initialized")
except ImportError as e:
    print(f"❌ Missing database.py: {e}")
    sys.exit(1)

try:
    from intelbase_api import IntelbaseAPI
    print("🔑 Initializing Intelbase API...")
    intelbase_primary = IntelbaseAPI(config.INTELBASE_API_KEYS["primary"])
    
    if config.INTELBASE_API_KEYS.get("secondary"):
        intelbase_secondary = IntelbaseAPI(config.INTELBASE_API_KEYS["secondary"])
        print("✅ Secondary API key loaded for admin bulk")
    else:
        intelbase_secondary = intelbase_primary
        print("⚠️ Using primary API for all requests")
        
    print("✅ Intelbase API ready")
except ImportError as e:
    print(f"❌ Missing intelbase_api.py: {e}")
    sys.exit(1)

# Email regex pattern
EMAIL_REGEX = r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'

class IntelbaseBot:
    def __init__(self):
        self.app = None
        self.messages_to_delete = {}  # Store message IDs for auto-deletion
        self.user_lookup_tasks = {}   # Track user lookup tasks
    
    def setup_handlers(self, application: Application):
        # Command handlers
        application.add_handler(CommandHandler("start", self.start_command))
        application.add_handler(CommandHandler("help", self.help_command))
        application.add_handler(CommandHandler("verify", self.verify_command))
        application.add_handler(CommandHandler("contact", self.contact_command))
        application.add_handler(CommandHandler("stats", self.stats_command))
        application.add_handler(CommandHandler("admin", self.admin_command))
        application.add_handler(CommandHandler("export", self.export_command))
        application.add_handler(CommandHandler("bulk", self.bulk_command))
        
        # Callback handlers
        application.add_handler(CallbackQueryHandler(self.terms_callback, pattern="^terms_"))
        application.add_handler(CallbackQueryHandler(self.admin_callback_handler, pattern="^admin_"))
        application.add_handler(CallbackQueryHandler(self.admin_callback_handler, pattern="^verify_"))
        
        # Message handlers
        application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_message))
        application.add_handler(MessageHandler(filters.Document.ALL, self.handle_document))
        
        # Error handler
        application.add_error_handler(self.error_handler)
    
    async def delete_message_safe(self, chat_id: int, message_id: int, context: ContextTypes.DEFAULT_TYPE):
        """Safely delete a message with error handling"""
        try:
            await context.bot.delete_message(chat_id=chat_id, message_id=message_id)
            return True
        except BadRequest as e:
            if "message to delete not found" in str(e):
                logger.debug(f"Message {message_id} already deleted")
            else:
                logger.warning(f"Failed to delete message {message_id}: {e}")
            return False
        except Exception as e:
            logger.error(f"Error deleting message {message_id}: {e}")
            return False
    
    async def auto_delete_later(self, chat_id: int, message_id: int, context: ContextTypes.DEFAULT_TYPE, delay_seconds: int = 600):
        """Auto delete message after specified seconds (10 minutes default)"""
        await asyncio.sleep(delay_seconds)
        await self.delete_message_safe(chat_id, message_id, context)
    
    async def send_emoji_rain(self, chat_id: int, context: ContextTypes.DEFAULT_TYPE):
        """Send celebration emoji rain for approved users"""
        try:
            # Celebration message
            await context.bot.send_message(
                chat_id=chat_id,
                text="🎉 *WELCOME TO GMAIL BOT!*\n\n"
                     "✨ Your account has been approved! ✨\n\n"
                     "🎊 You can now use all features:\n"
                     "• Email lookup with full details\n"
                     "• Data breach detection\n"
                     "• Google account information\n"
                     "• And much more!\n\n"
                     "📧 Just send any email to get started!",
                parse_mode='Markdown'
            )
            
            # Emoji rain effect
            emojis = ["🎉", "🎊", "✨", "🥳", "🎈", "👏", "🔥", "💫", "🌟", "⭐"]
            
            for i in range(3):  # Send 3 rounds of emojis
                emoji_line = " ".join(emojis[i*3:(i+1)*3])
                await context.bot.send_message(chat_id=chat_id, text=emoji_line)
                await asyncio.sleep(0.5)
            
            # Final celebration
            await context.bot.send_message(
                chat_id=chat_id,
                text="✅ *Account Fully Activated!*\n\n"
                     "You're all set! Start by sending any email address.\n\n"
                     "Use /help for command list.",
                parse_mode='Markdown'
            )
            
        except Exception as e:
            logger.error(f"Emoji rain failed: {e}")
    
    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Start command with auto terms"""
        user = update.effective_user
        
        # Add user to database
        db.add_user(
            user_id=user.id,
            username=user.username,
            first_name=user.first_name,
            last_name=user.last_name
        )
        
        # Show terms immediately
        terms_text = (
            "🔍 *Gmail Email Lookup Bot*\n\n"
            "📋 *Features:*\n"
            "✅ Complete email intelligence\n"
            "✅ Data breach detection\n"
            "✅ Google account information\n"
            "✅ Admin verification system\n\n"
            "📜 *Terms & Conditions:*\n"
            "1. Legitimate use only\n"
            "2. Only check emails you own/have permission for\n"
            "3. No illegal activities\n"
            "4. Admin can revoke access\n"
            "5. Messages auto-delete for privacy\n\n"
            "⚠️ *Note:* Results auto-delete after 10 minutes\n\n"
            "Do you accept?"
        )
        
        keyboard = [
            [
                InlineKeyboardButton("✅ I Accept", callback_data="terms_accept"),
                InlineKeyboardButton("❌ I Decline", callback_data="terms_decline")
            ]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            terms_text,
            reply_markup=reply_markup,
            parse_mode='Markdown'
        )
    
    async def terms_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle terms acceptance"""
        query = update.callback_query
        await query.answer()
        
        user_id = query.from_user.id
        
        if query.data == "terms_accept":
            # Update user
            db.update_user(user_id, terms_accepted=True)
            
            # Send verification request to admin
            user = db.get_user(user_id)
            db.add_verification_request(
                user_id=user_id,
                username=user.username if user else f"User{user_id}",
                message="Auto-request after terms acceptance"
            )
            
            # Notify admin
            try:
                await context.bot.send_message(
                    chat_id=config.ADMIN_ID,
                    text=f"🆕 Verification request from @{user.username if user else 'N/A'} (ID: {user_id})",
                    parse_mode='Markdown'
                )
            except:
                pass
            
            await query.edit_message_text(
                "✅ *Terms Accepted!*\n\n"
                "📨 Verification request sent to admin.\n"
                "⏳ You'll be notified when approved.\n\n"
                "Once verified, you can:\n"
                "• Send any email to lookup\n"
                "• Get complete formatted results\n"
                "• See data breaches & Google info\n\n"
                "Use /verify to check status.",
                parse_mode='Markdown'
            )
        
        elif query.data == "terms_decline":
            await query.edit_message_text(
                "❌ Terms Declined. Use /start to try again."
            )
    
    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show help"""
        user_id = update.effective_user.id
        is_admin = user_id == config.ADMIN_ID
        
        help_text = "🔍 *Gmail Email Lookup Bot*\n\n"
        help_text += "📋 *Commands:*\n"
        help_text += "• /start - Start bot & accept terms\n"
        help_text += "• /help - Show this help\n"
        help_text += "• /verify - Check verification status\n"
        help_text += "• /contact - Contact admin\n"
        help_text += "• /stats - Your statistics\n"
        
        if is_admin:
            help_text += "\n👑 *Admin Commands:*\n"
            help_text += "• /admin - Admin control panel\n"
            help_text += "• /export - Export all user data (Excel)\n"
            help_text += "• /bulk - Bulk email checking\n"
            help_text += "• Send .txt file with emails for bulk check\n"
        
        help_text += "\n📧 *How to use:*\n"
        help_text += "1. Accept terms with /start\n"
        help_text += "2. Wait for admin verification\n"
        help_text += "3. Once verified, send any email address\n"
        help_text += "4. You'll receive formatted results\n\n"
        
        help_text += "🔒 *Privacy Features:*\n"
        help_text += "• User messages auto-delete instantly\n"
        help_text += "• Results auto-delete after 10 minutes\n"
        help_text += "• Admin messages are permanent\n\n"
        
        help_text += "🔐 *Powered by KING*"
        
        await update.message.reply_text(help_text, parse_mode='Markdown')
    
    async def verify_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Check verification status"""
        user_id = update.effective_user.id
        user = db.get_user(user_id)
        
        if not user:
            await update.message.reply_text("Use /start first.")
            return
        
        if not user.terms_accepted:
            await update.message.reply_text("Accept terms first with /start")
            return
        
        if user.is_verified:
            await update.message.reply_text(
                "✅ *Verified!*\n\n"
                "You can now lookup emails by sending them directly.\n"
                "📧 Just send any email address to start.\n\n"
                "🔒 Note: Your messages auto-delete for privacy.",
                parse_mode='Markdown'
            )
        else:
            await update.message.reply_text(
                "⏳ *Pending Verification*\n\n"
                "Your verification request is pending admin approval.\n"
                "You'll be notified when approved.",
                parse_mode='Markdown'
            )
    
    async def contact_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Contact admin"""
        keyboard = [[InlineKeyboardButton("📨 Contact Admin", url=f"tg://user?id={config.ADMIN_ID}")]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            "Click to contact admin:",
            reply_markup=reply_markup
        )
    
    async def stats_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show user stats"""
        user_id = update.effective_user.id
        user = db.get_user(user_id)
        
        if not user:
            await update.message.reply_text("Use /start first.")
            return
        
        stats = (
            f"📊 *Your Stats*\n\n"
            f"• Username: @{user.username or 'N/A'}\n"
            f"• Terms: {'✅ Accepted' if user.terms_accepted else '❌ Not accepted'}\n"
            f"• Verified: {'✅ Yes' if user.is_verified else '❌ No'}\n"
            f"• Daily limit: {user.daily_limit}\n"
            f"• Used today: {user.emails_checked_today}/{user.daily_limit}\n"
            f"• Total lookups: {user.total_checks}"
        )
        
        await update.message.reply_text(stats, parse_mode='Markdown')
    
    async def admin_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Admin command handler - ADMIN ONLY"""
        user_id = update.effective_user.id
        
        if user_id != config.ADMIN_ID:
            await update.message.reply_text("⛔️ Admin only!")
            return
        
        keyboard = [
            [InlineKeyboardButton("📊 View Statistics", callback_data="admin_stats")],
            [InlineKeyboardButton("👥 Pending Verifications", callback_data="admin_pending")],
            [InlineKeyboardButton("📋 All Users", callback_data="admin_users")],
            [InlineKeyboardButton("📥 Export All Data", callback_data="admin_export")],
            [InlineKeyboardButton("📧 Bulk Email Check", callback_data="admin_bulk")],
            [InlineKeyboardButton("🔄 Reset Daily Limits", callback_data="admin_reset")]
        ]
        
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            "🔧 *Admin Panel*\n\n"
            f"👑 Admin ID: `{config.ADMIN_ID}`\n"
            "Select an option:",
            reply_markup=reply_markup,
            parse_mode='Markdown'
        )
    
    async def export_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Export all user data - ADMIN ONLY"""
        user_id = update.effective_user.id
        
        if user_id != config.ADMIN_ID:
            await update.message.reply_text("⛔️ Admin only!")
            return
        
        msg = await update.message.reply_text("📊 Generating Excel export with ALL user data...")
        
        try:
            # Get all searches from database
            searches = db.get_all_searches()
            
            if not searches:
                await msg.edit_text("📭 No data to export yet.")
                return
            
            # Prepare Excel data
            search_data = []
            user_summary = {}
            
            for search in searches:
                try:
                    # Parse result
                    result = json.loads(search.result) if isinstance(search.result, str) else search.result
                    
                    # Add to search data
                    search_data.append({
                        'User ID': search.user_id,
                        'Email': search.email,
                        'Timestamp': search.timestamp.strftime('%Y-%m-%d %H:%M:%S'),
                        'Source': search.source or 'single',
                        'API Used': search.api_used or 'primary',
                        'First Seen': result.get('lookup_info', {}).get('first_seen', 'N/A'),
                        'Last Seen': result.get('lookup_info', {}).get('last_seen', 'N/A'),
                        'Data Breaches': result.get('data_breaches', {}).get('amount', 0),
                        'Breach Sources': result.get('data_breaches', {}).get('sources', 0),
                        'Email Provider': result.get('accounts', [{}])[0].get('email_provider', 'N/A'),
                        'Google ID': result.get('google', {}).get('id', 'N/A')
                    })
                    
                    # Count per user
                    if search.user_id not in user_summary:
                        user_summary[search.user_id] = 0
                    user_summary[search.user_id] += 1
                    
                except Exception as e:
                    logger.error(f"Error parsing search {search.id}: {e}")
                    continue
            
            # Get all users
            users = db.get_all_users()
            user_data = []
            
            for user in users:
                search_count = user_summary.get(user.user_id, 0)
                user_data.append({
                    'User ID': user.user_id,
                    'Username': user.username or 'N/A',
                    'First Name': user.first_name or '',
                    'Last Name': user.last_name or '',
                    'Verified': 'Yes' if user.is_verified else 'No',
                    'Terms Accepted': 'Yes' if user.terms_accepted else 'No',
                    'Total Searches': search_count,
                    'Daily Limit': user.daily_limit,
                    'Today Checks': user.emails_checked_today,
                    'Created At': user.created_at.strftime('%Y-%m-%d %H:%M:%S'),
                    'Last Active': user.last_active.strftime('%Y-%m-%d %H:%M:%S')
                })
            
            # Create Excel file in memory
            output = BytesIO()
            
            with pd.ExcelWriter(output, engine='openpyxl') as writer:
                # Searches sheet
                if search_data:
                    searches_df = pd.DataFrame(search_data)
                    searches_df.to_excel(writer, sheet_name='All Searches', index=False)
                
                # Users sheet
                if user_data:
                    users_df = pd.DataFrame(user_data)
                    users_df.to_excel(writer, sheet_name='All Users', index=False)
                
                # Summary sheet
                summary_data = {
                    'Metric': ['Total Users', 'Verified Users', 'Total Searches', 
                              'Unique Emails', 'Export Date'],
                    'Value': [len(user_data), 
                             sum(1 for u in user_data if u['Verified'] == 'Yes'),
                             len(search_data),
                             len(set(s['Email'] for s in search_data)),
                             datetime.now().strftime('%Y-%m-%d %H:%M:%S')]
                }
                summary_df = pd.DataFrame(summary_data)
                summary_df.to_excel(writer, sheet_name='Summary', index=False)
            
            output.seek(0)
            
            # Send Excel file
            await update.message.reply_document(
                document=output,
                filename=f"intelbase_complete_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
                caption="📊 *Complete Data Export*\n\n"
                       f"• Total users: {len(user_Intelbasedata)}\n"
                       f"• Total searches: {len(search_data)}\n"
                       f"• Unique emails: {len(set(s['Email'] for s in search_data))}\n\n"
                       "📁 Contains all user data and searches",
                parse_mode='Markdown'
            )
            
            await msg.edit_text("✅ Export completed! File sent above.")
            
        except Exception as e:
            logger.error(f"Export error: {e}")
            await msg.edit_text(f"❌ Export failed: {str(e)}")
    
    async def bulk_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Admin bulk email checking - ADMIN ONLY"""
        user_id = update.effective_user.id
        
        if user_id != config.ADMIN_ID:
            await update.message.reply_text("⛔️ Admin only!")
            return
        
        if context.args:
            # Bulk check from command arguments
            emails = []
            for arg in context.args:
                emails.extend(re.findall(EMAIL_REGEX, arg))
            
            if emails:
                await self._process_admin_bulk(update, context, emails)
                return
        
        await update.message.reply_text(
            "📧 *Admin Bulk Email Check*\n\n"
            "Send emails in one of these formats:\n\n"
            "1. *Command with emails:*\n"
            "`/bulk email1@gmail.com email2@yahoo.com`\n\n"
            "2. *Upload .txt file* with one email per line\n\n"
            "3. *Send message* with multiple emails\n\n"
            "⚠️ *Note:* Uses secondary API key if available\n"
            "📤 *Format:* One detailed message per email",
            parse_mode='Markdown'
        )
    
    async def _process_admin_bulk(self, update: Update, context: ContextTypes.DEFAULT_TYPE, emails: List[str]):
        """Process bulk emails for admin - ONE MESSAGE PER EMAIL"""
        processing_msg = await update.message.reply_text(f"📧 Processing {len(emails)} emails in bulk...")
        
        try:
            successful = 0
            failed = []
            
            for i, email in enumerate(emails):
                try:
                    # Show progress
                    progress_msg = await update.message.reply_text(
                        f"🔄 Processing email {i+1}/{len(emails)}: `{email}`"
                    )
                    
                    # Use secondary API for bulk (or primary if only one)
                    api_to_use = intelbase_secondary if len(emails) > 1 else intelbase_primary
                    result = api_to_use.lookup_email(email)
                    
                    if result.get('error'):
                        failed.append(email)
                        await progress_msg.edit_text(f"❌ Failed: `{email}` - {result.get('message', 'Unknown error')}")
                    else:
                        # Format and send result as ONE MESSAGE
                        formatted_result = self._format_email_response(result)
                        result_msg = await update.message.reply_text(
                            formatted_result,
                            parse_mode='Markdown',
                            disable_web_page_preview=True
                        )
                        
                        successful += 1
                        
                        # Save to database as admin search
                        db.add_search(
                            user_id=config.ADMIN_ID,
                            email=email,
                            result=result,
                            source='admin_bulk',
                            api_used='secondary' if len(emails) > 1 else 'primary'
                        )
                    
                    # Delete progress message
                    await self.delete_message_safe(update.effective_chat.id, progress_msg.message_id, context)
                    
                    # Small delay to avoid rate limiting
                    await asyncio.sleep(0.5)
                    
                except Exception as e:
                    failed.append(email)
                    logger.error(f"Bulk error for {email}: {e}")
            
            # Send final summary
            summary = (
                f"📊 *Bulk Processing Complete*\n\n"
                f"📧 Total emails: `{len(emails)}`\n"
                f"✅ Successful: `{successful}`\n"
                f"❌ Failed: `{len(failed)}`\n\n"
            )
            
            if failed:
                summary += f"Failed emails:\n"
                for email in failed[:5]:
                    summary += f"• `{email}`\n"
                if len(failed) > 5:
                    summary += f"• ... and {len(failed) - 5} more\n"
            
            await processing_msg.edit_text(summary, parse_mode='Markdown')
            
        except Exception as e:
            logger.error(f"Bulk processing error: {e}")
            await processing_msg.edit_text(f"❌ Bulk processing failed: {str(e)}")
    
    async def admin_callback_handler(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle admin callbacks - ADMIN ONLY"""
        query = update.callback_query
        await query.answer()
        
        user_id = query.from_user.id
        
        if user_id != config.ADMIN_ID:
            await query.edit_message_text("⛔️ Admin only!")
            return
        
        if query.data == "admin_stats":
            await self._show_admin_stats(query)
        elif query.data == "admin_pending":
            await self._show_pending_verifications(query, context)
        elif query.data == "admin_users":
            await self._show_all_users(query)
        elif query.data == "admin_export":
            await self._export_callback(query, context)
        elif query.data == "admin_bulk":
            await query.edit_message_text(
                "📧 *Admin Bulk Check*\n\n"
                "Use /bulk command or send .txt file with emails.\n\n"
                "Example:\n"
                "`/bulk email1@gmail.com email2@yahoo.com`\n\n"
                "📤 *Format:* One detailed message per email",
                parse_mode='Markdown'
            )
        elif query.data == "admin_reset":
            await self._reset_daily_limits(query)
        elif query.data.startswith("verify_"):
            await self._handle_verification_callback(query, context)
    
    async def _show_admin_stats(self, query):
        """Show admin statistics"""
        try:
            users = db.get_all_users()
            searches = db.get_all_searches()
            
            total_users = len(users)
            verified_users = sum(1 for u in users if u.is_verified)
            pending_requests = len(db.get_pending_verifications())
            total_searches = len(searches)
            
            # Today's searches
            today = datetime.now().date()
            today_searches = sum(1 for s in searches if s.timestamp.date() == today)
            
            # Unique emails checked
            unique_emails = len(set(s.email for s in searches))
            
            stats_text = (
                "📊 *Admin Statistics*\n\n"
                f"• Total Users: `{total_users}`\n"
                f"• Verified Users: `{verified_users}`\n"
                f"• Pending Verifications: `{pending_requests}`\n"
                f"• Total Searches: `{total_searches}`\n"
                f"• Today's Searches: `{today_searches}`\n"
                f"• Unique Emails: `{unique_emails}`\n\n"
                f"🔄 Updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            )
            
            await query.edit_message_text(stats_text, parse_mode='Markdown')
            
        except Exception as e:
            logger.error(f"Stats error: {e}")
            await query.edit_message_text(f"❌ Error: {str(e)}")
    
    async def _show_pending_verifications(self, query, context):
        """Show pending verification requests"""
        try:
            pending = db.get_pending_verifications()
            
            if not pending:
                await query.edit_message_text("✅ No pending verification requests.")
                return
            
            text = "⏳ *Pending Verification Requests*\n\n"
            
            for req in pending[:5]:
                user_id = req.user_id
                username = req.username or f"User{user_id}"
                created_at = req.created_at.strftime('%Y-%m-%d %H:%M')
                
                text += f"👤 User: `{username}`\n"
                text += f"🆔 ID: `{user_id}`\n"
                text += f"📅 Requested: {created_at}\n"
                
                if req.message:
                    text += f"📝 Message: {req.message[:50]}...\n"
                
                # Add approve/reject buttons
                keyboard = [
                    [
                        InlineKeyboardButton(f"✅ Approve {username}", 
                                           callback_data=f"verify_approve_{user_id}"),
                        InlineKeyboardButton(f"❌ Reject {username}", 
                                           callback_data=f"verify_reject_{user_id}")
                    ]
                ]
                
                text += "─" * 30 + "\n"
            
            reply_markup = InlineKeyboardMarkup(keyboard)
            await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='Markdown')
            
        except Exception as e:
            logger.error(f"Pending error: {e}")
            await query.edit_message_text(f"❌ Error: {str(e)}")
    
    async def _show_all_users(self, query):
        """Show all users"""
        try:
            users = db.get_all_users()
            
            if not users:
                await query.edit_message_text("📭 No users yet.")
                return
            
            text = "👥 *All Users*\n\n"
            
            for user in users[:20]:
                text += f"• @{user.username or 'N/A'} (ID: `{user.user_id}`)\n"
                text += f"  Status: {'✅ Verified' if user.is_verified else '❌ Not verified'}\n"
                text += f"  Terms: {'✅ Accepted' if user.terms_accepted else '❌ Not accepted'}\n"
                text += f"  Searches: {user.total_checks}\n"
                text += "─" * 30 + "\n"
            
            if len(users) > 20:
                text += f"\n📄 Showing 1-20 of {len(users)} users"
            
            await query.edit_message_text(text, parse_mode='Markdown')
            
        except Exception as e:
            logger.error(f"Users error: {e}")
            await query.edit_message_text(f"❌ Error: {str(e)}")
    
    async def _export_callback(self, query, context):
        """Handle export from callback"""
        await query.edit_message_text("📊 Generating export... Use /export command for Excel file.")
    
    async def _reset_daily_limits(self, query):
        """Reset daily limits"""
        try:
            db.reset_daily_counts()
            await query.edit_message_text("✅ Daily limits reset for all users!")
        except Exception as e:
            logger.error(f"Reset error: {e}")
            await query.edit_message_text(f"❌ Error: {str(e)}")
    
    async def _handle_verification_callback(self, query, context):
        """Handle verification approval/rejection with celebration"""
        try:
            data = query.data
            action = data.split('_')[1]  # approve or reject
            user_id = int(data.split('_')[2])
            
            if action == 'approve':
                # Approve user
                db.approve_verification(user_id, config.ADMIN_ID)
                
                # Send celebration emoji rain to user
                asyncio.create_task(self.send_emoji_rain(user_id, context))
                
                # Notify user
                try:
                    await context.bot.send_message(
                        chat_id=user_id,
                        text="🎉 *Account Approved!*\n\n"
                             "Your account has been verified by admin!\n"
                             "Check your messages for the celebration! 🎊",
                        parse_mode='Markdown'
                    )
                except Exception as e:
                    logger.error(f"Failed to notify user {user_id}: {e}")
                
                await query.edit_message_text(f"✅ User `{user_id}` approved and celebration sent!")
                
            elif action == 'reject':
                # Reject user
                db.reject_verification(user_id, config.ADMIN_ID)
                
                # Notify user
                try:
                    await context.bot.send_message(
                        chat_id=user_id,
                        text="❌ *Verification Rejected*\n\n"
                             "Your verification request was rejected by admin.\n\n"
                             "Contact admin using /contact if needed.",
                        parse_mode='Markdown'
                    )
                except Exception as e:
                    logger.error(f"Failed to notify user {user_id}: {e}")
                
                await query.edit_message_text(f"❌ User `{user_id}` rejected and notified!")
            
        except Exception as e:
            logger.error(f"Verification callback error: {e}")
            await query.edit_message_text(f"❌ Error: {str(e)}")
    
    async def handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle email lookup messages with auto-delete feature"""
        user_id = update.effective_user.id
        user = db.get_user(user_id)
        chat_id = update.effective_chat.id
        message_id = update.message.message_id
        
        # Check if user is admin (admins can lookup without verification)
        is_admin = user_id == config.ADMIN_ID
        
        if not user and not is_admin:
            await update.message.reply_text("Use /start first.")
            return
        
        if not is_admin:
            # Regular user checks
            if not user.terms_accepted:
                await update.message.reply_text("Accept terms first with /start")
                return
            
            if not user.is_verified:
                await update.message.reply_text(
                    "⛔️ *Not Verified Yet*\n\n"
                    "Your account is pending admin verification.\n"
                    "You'll be notified when approved.\n\n"
                    "Use /verify to check status.",
                    parse_mode='Markdown'
                )
                return
            
            # Check daily limit
            if user.emails_checked_today >= user.daily_limit:
                await update.message.reply_text(
                    f"⏳ Daily limit reached ({user.daily_limit}). Try tomorrow.",
                    parse_mode='Markdown'
                )
                return
        
        text = update.message.text.strip()
        
        # Extract email
        emails = re.findall(EMAIL_REGEX, text)
        
        if not emails:
            await update.message.reply_text(
                "❌ Please send a valid email address.\n"
                "Example: `user@gmail.com`",
                parse_mode='Markdown'
            )
            return
        
        email = emails[0]
        
        # For NON-ADMIN users: Auto-delete the user's message instantly
        if not is_admin:
            await self.delete_message_safe(chat_id, message_id, context)
        
        # Process email lookup
        await self._lookup_email_formatted(update, context, email, user, is_admin)
    
    async def handle_document(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle file uploads - ADMIN ONLY for bulk processing"""
        user_id = update.effective_user.id
        
        # Only admin can upload files for bulk processing
        if user_id != config.ADMIN_ID:
            await update.message.reply_text("⛔️ File uploads are admin-only for bulk processing.")
            return
        
        document = update.message.document
        
        if not document.file_name.endswith('.txt'):
            await update.message.reply_text("❌ Please upload a .txt file with one email per line.")
            return
        
        msg = await update.message.reply_text("📁 Processing uploaded file...")
        
        try:
            # Download file
            file = await document.get_file()
            file_path = f"uploads/{document.file_name}"
            os.makedirs("uploads", exist_ok=True)
            await file.download_to_drive(file_path)
            
            # Read emails
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            emails = re.findall(EMAIL_REGEX, content)
            
            if not emails:
                await msg.edit_text("❌ No valid emails found in file.")
                os.remove(file_path)
                return
            
            await msg.edit_text(f"📧 Found {len(emails)} emails in file. Processing...")
            
            # Process bulk emails (ONE MESSAGE PER EMAIL)
            await self._process_admin_bulk(update, context, emails)
            
            os.remove(file_path)
            
        except Exception as e:
            logger.error(f"File processing error: {e}")
            await msg.edit_text(f"❌ File error: {str(e)[:100]}")
            if os.path.exists(file_path):
                os.remove(file_path)
    
    async def _lookup_email_formatted(self, update: Update, context: ContextTypes.DEFAULT_TYPE, 
                                     email: str, user, is_admin: bool = False):
        """Lookup email and send formatted response with auto-delete"""
        chat_id = update.effective_chat.id
        
        # Show loading message (auto-delete for non-admin)
        loading_msg = await update.message.reply_text(
            f"🔍 Loading email lookup for `{email}`..."
        )
        
        try:
            # Call Intelbase API
            result = intelbase_primary.lookup_email(email)
            
            if result.get('error'):
                await loading_msg.edit_text(
                    f"❌ Intelbase API Error:\n{result.get('message', 'Unknown error')}",
                    parse_mode='Markdown'
                )
                return
            
            # Save to database
            user_id = config.ADMIN_ID if is_admin else (user.user_id if user else 0)
            db.add_search(
                user_id=user_id,
                email=email,
                result=result,
                source='admin' if is_admin else 'user'
            )
            
            # Delete loading message
            if not is_admin:  # Auto-delete for non-admin
                await self.delete_message_safe(chat_id, loading_msg.message_id, context)
            
            # Format and send results
            formatted_result = self._format_email_response(result)
            result_msg = await update.message.reply_text(
                formatted_result,
                parse_mode='Markdown',
                disable_web_page_preview=True
            )
            
            # For NON-ADMIN: Schedule auto-delete after 10 minutes
            if not is_admin:
                asyncio.create_task(
                    self.auto_delete_later(chat_id, result_msg.message_id, context, 600)
                )
            
            # Send Google profile image if available
            if result.get('google', {}).get('profile_image'):
                try:
                    photo_msg = await update.message.reply_photo(
                        photo=result['google']['profile_image'],
                        caption="📸 Google Profile Image"
                    )
                    
                    # Auto-delete photo for non-admin after 10 minutes
                    if not is_admin:
                        asyncio.create_task(
                            self.auto_delete_later(chat_id, photo_msg.message_id, context, 600)
                        )
                except:
                    pass
            
        except Exception as e:
            logger.error(f"Lookup failed: {e}")
            await loading_msg.edit_text(
                f"❌ Lookup failed for `{email}`\nError: {str(e)[:100]}",
                parse_mode='Markdown'
            )
    
    def _format_email_response(self, result: Dict) -> str:
        """Format email lookup results beautifully based on actual JSON structure"""
        email = result.get('email', 'N/A')
        raw_data = result.get('raw_data', {})
        
        # Extract data from the JSON structure you provided
        meta = raw_data.get('meta', {})
        identifier = raw_data.get('identifier', {})
        data_breaches = raw_data.get('data_breaches', {})
        validator = raw_data.get('validator', {})
        
        # Format dates
        first_seen = meta.get('first_seen', 'N/A')
        last_seen = meta.get('last_seen', 'N/A')
        
        if first_seen != 'N/A':
            try:
                dt = datetime.fromisoformat(first_seen.replace('Z', '+00:00'))
                first_seen = dt.strftime('%b %d, %Y')
            except:
                pass
        
        if last_seen != 'N/A':
            try:
                dt = datetime.fromisoformat(last_seen.replace('Z', '+00:00'))
                last_seen = dt.strftime('%b %d, %Y')
            except:
                pass
        
        # Extract accounts info
        accounts = identifier.get('accounts', [])
        email_provider = 'Unknown'
        can_receive_email = False
        
        google_info = {}
        for account in accounts:
            module_name = account.get('module', {}).get('name', '')
            data = account.get('data', {})
            
            if module_name == 'domain':
                email_provider = data.get('email_provider', 'Unknown').title()
                can_receive_email = data.get('can_receive_email', False)
            
            elif module_name == 'google':
                google_info = {
                    'last_seen': data.get('last_seen_date', ''),
                    'avatar_url': data.get('avatar_url', ''),
                    'profile_url': data.get('profile_url', ''),
                    'enterprise_user': data.get('enterprise_user', False),
                    'entity_type': data.get('google_chat_extended_data', {}).get('entity_type', ''),
                    'active_apps': data.get('active_google_apps', []),
                    'google_stats': data.get('google_stats', {})
                }
        
        # Extract validator info
        registered = validator.get('registered', [])
        unregistered = validator.get('unregistered', [])
        
        # Format registered services
        registered_services = []
        for service in registered[:10]:  # Show first 10
            name = service.get('name_formatted', service.get('name', ''))
            if name:
                registered_services.append(name)
        
        # Build response
        response = f"🔍 *Gmail Lookup Results*\n\n"
        response += f"📧 *Email:* `{email}`\n"
        response += f"📅 *First Seen:* {first_seen}\n"
        response += f"📅 *Last Seen:* {last_seen}\n\n"
        
        # Data Breaches Section
        breach_count = data_breaches.get('amount', 0)
        breach_sources = data_breaches.get('sources', 0)
        
        if breach_count > 0:
            response += f"🛡️ *DATA BREACHES ({breach_count} breaches from {breach_sources} sources)*\n"
            breaches = data_breaches.get('results', [])
            for breach in breaches[:3]:  # Show first 3
                response += f"├─ *{breach.get('source', 'Unknown')}*\n"
                if breach.get('date'):
                    response += f"│  Date: `{breach.get('date')}`\n"
                if breach.get('username'):
                    response += f"│  Username: `{breach.get('username')}`\n"
                response += "└─\n"
        else:
            response += f"🛡️ *DATA BREACHES*\n✅ No data breaches found (Safe)\n\n"
        
        # Email Account Section
        response += f"📧 *EMAIL ACCOUNT*\n"
        response += f"• Domain: `{email.split('@')[1] if '@' in email else 'Unknown'}`\n"
        response += f"• Provider: {email_provider}\n"
        response += f"• Can receive email: {'✅ Yes' if can_receive_email else '❌ No'}\n\n"
        
        # Google Account Section (if found)
        if google_info:
            response += f"🔵 *GOOGLE ACCOUNT FOUND*\n"
            
            if google_info.get('last_seen'):
                try:
                    dt = datetime.fromisoformat(google_info['last_seen'].replace('Z', '+00:00'))
                    last_seen_formatted = dt.strftime('%b %d, %Y (%I:%M %p UTC)')
                    response += f"• Last Active: {last_seen_formatted}\n"
                except:
                    response += f"• Last Active: {google_info['last_seen']}\n"
            
            if google_info.get('active_apps'):
                apps = ", ".join(google_info['active_apps'][:5])
                response += f"• Google Apps: {apps}\n"
            
            if google_info.get('entity_type'):
                response += f"• Google Chat Type: `{google_info['entity_type']}`\n"
            
            response += f"• Enterprise User: {'✅ Yes' if google_info.get('enterprise_user') else '❌ No'}\n"
            
            # Google Stats
            stats = google_info.get('google_stats', {})
            if stats:
                response += f"• Google Stats:\n"
                response += f"  ├─ Reviews: {stats.get('reviews', 0)}\n"
                response += f"  ├─ Ratings: {stats.get('ratings', 0)}\n"
                response += f"  ├─ Photos: {stats.get('photos', 0)}\n"
                response += f"  └─ Videos: {stats.get('videos', 0)}\n"
            
            response += "\n"
        
        # Registered Services Section
        if registered_services:
            response += f"✅ *REGISTERED ACCOUNTS ({len(registered_services)} services)*\n"
            for i, service in enumerate(registered_services[:8]):  # Show first 8
                response += f"{i+1}. {service}\n"
            
            if len(registered_services) > 8:
                response += f"... and {len(registered_services) - 8} more\n"
            response += "\n"
        
        # Not Registered Services
        unreg_count = len(unregistered)
        if unreg_count > 0:
            response += f"⛔ *NOT REGISTERED ({unreg_count} services)*\n"
            
            # Get unique service names
            unreg_names = []
            for service in unregistered:
                name = service.get('name_formatted', service.get('name', ''))
                if name and name not in unreg_names:
                    unreg_names.append(name)
            
            # Show first 6 unique names
            for name in unreg_names[:6]:
                response += f"• {name}\n"
            
            if len(unreg_names) > 6:
                response += f"• ... and {len(unreg_names) - 6} more\n"
            response += "\n"
        
        # Security Summary
        response += f"🔐 *SECURITY SUMMARY*\n"
        response += f"• Data breaches: {'✅ Safe' if breach_count == 0 else f'⚠️ {breach_count} breaches'}\n"
        response += f"• Google account: {'✅ Found' if google_info else '❌ Not found'}\n"
        response += f"• Enterprise user: {'✅ Yes' if google_info.get('enterprise_user') else '❌ No'}\n"
        response += f"• Services checked: {len(registered) + unreg_count}\n\n"
        
        # Footer
        response += "─" * 40 + "\n"
        response += "🔍 *Powered by KING*\n"
        response += "🛡️ *Data privacy protected*\n"
        
        # Add auto-delete notice for non-admin
        if 'admin' not in result.get('source', ''):
            response += "⏰ *Note: This message auto-deletes in 10 minutes*"
        
        return response
    
    async def error_handler(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Error handler"""
        logger.error(f"Error: {context.error}", exc_info=True)
        
        if update and update.effective_message:
            try:
                await update.effective_message.reply_text(
                    "❌ An error occurred. Please try again."
                )
            except:
                pass
    
    def run(self):
        """Start the bot"""
        os.makedirs("uploads", exist_ok=True)
        os.makedirs("api_debug", exist_ok=True)
        os.makedirs("exports", exist_ok=True)
        
        try:
            self.app = Application.builder().token(config.BOT_TOKEN).build()
            self.setup_handlers(self.app)
            
            print("\n" + "="*60)
            print("🤖 GMAIL BOT - COMPLETE EDITION")
            print("="*60)
            print(f"👑 Admin ID: {config.ADMIN_ID}")
            print(f"🔑 Primary API: {config.INTELBASE_API_KEYS['primary'][:10]}...")
            if config.INTELBASE_API_KEYS.get("secondary"):
                print(f"🔑 Secondary API: {config.INTELBASE_API_KEYS['secondary'][:10]}...")
            print("\n🎯 KEY FEATURES:")
            print("✅ Admin-only commands with full security")
            print("✅ Bulk processing: One message per email")
            print("✅ Auto-delete: User messages delete instantly")
            print("✅ Auto-delete: Results delete after 10min (users only)")
            print("✅ Emoji rain celebration for approved users")
            print("✅ Beautiful formatted responses (no JSON files)")
            print("✅ Admin messages permanent (no auto-delete)")
            print("="*60 + "\n")
            
            self.app.run_polling(allowed_updates=Update.ALL_TYPES)
        except Exception as e:
            logger.error(f"Bot failed: {e}")
            print(f"❌ Bot failed: {e}")

if __name__ == '__main__':
    bot = IntelbaseBot()
    bot.run()