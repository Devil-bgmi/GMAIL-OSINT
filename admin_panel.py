# admin_panel.py
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
import pandas as pd
from io import BytesIO
import logging
from datetime import datetime
import json

logger = logging.getLogger(__name__)

class AdminPanel:
    def __init__(self, db, config):
        self.db = db
        self.config = config
    
    async def admin_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Admin command handler"""
        user_id = update.effective_user.id
        
        # Check if user is admin
        if user_id != self.config.ADMIN_ID:
            await update.message.reply_text("⛔️ This command is for administrators only.")
            return
        
        keyboard = [
            [InlineKeyboardButton("📊 View Statistics", callback_data="admin_stats")],
            [InlineKeyboardButton("👥 Pending Verifications", callback_data="admin_pending")],
            [InlineKeyboardButton("📋 All Users", callback_data="admin_users")],
            [InlineKeyboardButton("📥 Export Data", callback_data="admin_export")],
            [InlineKeyboardButton("🔄 Reset Daily Limits", callback_data="admin_reset")]
        ]
        
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            "🔧 *Admin Panel*\n\n"
            f"👑 Admin ID: `{self.config.ADMIN_ID}`\n"
            "Select an option:",
            reply_markup=reply_markup,
            parse_mode='Markdown'
        )
    
    async def admin_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle admin callbacks"""
        query = update.callback_query
        await query.answer()
        
        if query.data == "admin_stats":
            await self._show_stats(query)
        elif query.data == "admin_pending":
            await self._show_pending(query, context)
        elif query.data == "admin_users":
            await self._show_users(query)
        elif query.data == "admin_export":
            await self._export_data(query, context)
        elif query.data == "admin_reset":
            await self._reset_limits(query)
        elif query.data.startswith("verify_"):
            await self._handle_verification_callback(query, context)
    
    async def _show_stats(self, query):
        """Show bot statistics"""
        try:
            total_users = len(self.db.get_all_users())
            
            pending = self.db.get_pending_verifications()
            pending_count = len(pending) if pending else 0
            
            all_searches = self.db.get_all_searches()
            total_searches = len(all_searches) if all_searches else 0
            
            # Get verified users count
            users = self.db.get_all_users()
            verified_count = sum(1 for user in users if hasattr(user, 'is_verified') and user.is_verified)
            
            stats_text = (
                "📊 *Bot Statistics*\n\n"
                f"• Total Users: `{total_users}`\n"
                f"• Verified Users: `{verified_count}`\n"
                f"• Pending Verifications: `{pending_count}`\n"
                f"• Total Searches: `{total_searches}`\n\n"
                f"🔄 Last updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            )
            
            await query.edit_message_text(stats_text, parse_mode='Markdown')
            
        except Exception as e:
            logger.error(f"Stats error: {e}")
            await query.edit_message_text(f"❌ Error: {str(e)}")
    
    async def _show_pending(self, query, context):
        """Show pending verification requests"""
        try:
            pending = self.db.get_pending_verifications()
            
            if not pending:
                await query.edit_message_text("✅ No pending verification requests.")
                return
            
            text = "⏳ *Pending Verification Requests*\n\n"
            
            for i, req in enumerate(pending[:10]):  # Show first 10
                user_id = req.user_id
                username = req.username or f"User{user_id}"
                created_at = req.created_at.strftime('%Y-%m-%d %H:%M') if hasattr(req.created_at, 'strftime') else str(req.created_at)
                
                text += f"👤 *User {i+1}:*\n"
                text += f"   Username: `{username}`\n"
                text += f"   User ID: `{user_id}`\n"
                
                if req.first_name or req.last_name:
                    text += f"   Name: {req.first_name or ''} {req.last_name or ''}\n"
                
                text += f"   Requested: {created_at}\n"
                
                if req.message:
                    text += f"   Message: {req.message[:50]}...\n"
                
                # Add approve/reject buttons for this user
                if i == 0:  # Only show buttons for first user (Telegram limitation)
                    keyboard = [
                        [
                            InlineKeyboardButton(f"✅ Approve {username}", callback_data=f"verify_approve_{user_id}"),
                            InlineKeyboardButton(f"❌ Reject {username}", callback_data=f"verify_reject_{user_id}")
                        ]
                    ]
                
                text += "─" * 30 + "\n\n"
            
            # If more than 1 pending, add navigation
            if len(pending) > 1:
                text += f"📄 Showing 1-{min(10, len(pending))} of {len(pending)} pending requests\n"
                text += "Approve/reject the first user above, then refresh with /admin"
            
            reply_markup = InlineKeyboardMarkup(keyboard) if 'keyboard' in locals() else None
            
            await query.edit_message_text(
                text,
                reply_markup=reply_markup,
                parse_mode='Markdown'
            )
            
        except Exception as e:
            logger.error(f"Pending requests error: {e}")
            await query.edit_message_text(f"❌ Error: {str(e)}")
    
    async def _show_users(self, query):
        """Show all users"""
        try:
            users = self.db.get_all_users()
            
            if not users:
                await query.edit_message_text("📭 No users found.")
                return
            
            text = "👥 *All Users*\n\n"
            
            for i, user in enumerate(users[:20]):  # Show first 20
                text += f"{i+1}. @{user.username or 'N/A'} (ID: `{user.user_id}`)\n"
                text += f"   Status: {'✅ Verified' if user.is_verified else '❌ Not verified'}\n"
                text += f"   Terms: {'✅ Accepted' if user.terms_accepted else '❌ Not accepted'}\n"
                text += f"   Searches: {user.total_checks}\n"
                text += "─" * 30 + "\n"
            
            if len(users) > 20:
                text += f"\n📄 Showing 1-20 of {len(users)} users"
            
            await query.edit_message_text(text, parse_mode='Markdown')
            
        except Exception as e:
            logger.error(f"Users error: {e}")
            await query.edit_message_text(f"❌ Error: {str(e)}")
    
    async def _export_data(self, query, context):
        """Export all data to Excel"""
        try:
            await query.edit_message_text("⏳ Generating Excel export...")
            
            # Get users data
            users = self.db.get_all_users()
            user_data = []
            
            for user in users:
                user_data.append({
                    'User ID': user.user_id,
                    'Username': user.username or 'N/A',
                    'First Name': user.first_name or '',
                    'Last Name': user.last_name or '',
                    'Verified': 'Yes' if user.is_verified else 'No',
                    'Terms Accepted': 'Yes' if user.terms_accepted else 'No',
                    'Daily Limit': user.daily_limit,
                    'Today Checks': user.emails_checked_today,
                    'Total Checks': user.total_checks,
                    'Created At': user.created_at.strftime('%Y-%m-%d %H:%M:%S') if hasattr(user.created_at, 'strftime') else str(user.created_at),
                    'Last Active': user.last_active.strftime('%Y-%m-%d %H:%M:%S') if hasattr(user.last_active, 'strftime') else str(user.last_active)
                })
            
            # Get searches data
            searches = self.db.get_all_searches()
            search_data = []
            
            for search in searches:
                try:
                    result = json.loads(search.result) if isinstance(search.result, str) else search.result
                    search_data.append({
                        'User ID': search.user_id,
                        'Email': search.email,
                        'Timestamp': search.timestamp.strftime('%Y-%m-%d %H:%M:%S') if hasattr(search.timestamp, 'strftime') else str(search.timestamp),
                        'Source': search.source or 'single',
                        'Breaches Found': result.get('data_breaches', {}).get('amount', 0) if isinstance(result, dict) else 0
                    })
                except:
                    search_data.append({
                        'User ID': search.user_id,
                        'Email': search.email,
                        'Timestamp': search.timestamp.strftime('%Y-%m-%d %H:%M:%S') if hasattr(search.timestamp, 'strftime') else str(search.timestamp),
                        'Source': search.source or 'single',
                        'Breaches Found': 0
                    })
            
            # Create Excel file
            output = BytesIO()
            
            with pd.ExcelWriter(output, engine='openpyxl') as writer:
                # Users sheet
                if user_data:
                    users_df = pd.DataFrame(user_data)
                    users_df.to_excel(writer, sheet_name='Users', index=False)
                
                # Searches sheet
                if search_data:
                    searches_df = pd.DataFrame(search_data)
                    searches_df.to_excel(writer, sheet_name='Searches', index=False)
                
                # Summary sheet
                summary_data = {
                    'Metric': ['Total Users', 'Verified Users', 'Total Searches', 'Export Date'],
                    'Value': [len(user_data), sum(1 for u in user_data if u['Verified'] == 'Yes'), len(search_data), datetime.now().strftime('%Y-%m-%d %H:%M:%S')]
                }
                summary_df = pd.DataFrame(summary_data)
                summary_df.to_excel(writer, sheet_name='Summary', index=False)
            
            output.seek(0)
            
            # Send file
            await context.bot.send_document(
                chat_id=query.from_user.id,
                document=output,
                filename=f"intelbase_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
                caption="📊 Intelbase Bot Data Export"
            )
            
            await query.edit_message_text("✅ Export completed! Check your messages for the Excel file.")
            
        except Exception as e:
            logger.error(f"Export error: {e}")
            await query.edit_message_text(f"❌ Export failed: {str(e)}")
    
    async def _reset_limits(self, query):
        """Reset daily limits for all users"""
        try:
            result = self.db.reset_daily_counts()
            if result:
                await query.edit_message_text("✅ Daily limits reset for all users!")
            else:
                await query.edit_message_text("❌ Failed to reset limits.")
        except Exception as e:
            logger.error(f"Reset error: {e}")
            await query.edit_message_text(f"❌ Error: {str(e)}")
    
    async def _handle_verification_callback(self, query, context):
        """Handle verification approval/rejection"""
        try:
            data = query.data
            action = data.split('_')[1]  # approve or reject
            user_id = int(data.split('_')[2])
            
            admin_id = query.from_user.id
            
            if action == 'approve':
                # Approve the user
                success = self.db.approve_verification(user_id, admin_id)
                
                if success:
                    # Notify the user
                    try:
                        await context.bot.send_message(
                            chat_id=user_id,
                            text="🎉 *Verification Approved!*\n\n"
                                 "Your account has been verified by admin.\n"
                                 "You can now use the bot to lookup emails!\n\n"
                                 "📧 Just send any email address to start.",
                            parse_mode='Markdown'
                        )
                    except Exception as e:
                        logger.error(f"Failed to notify user {user_id}: {e}")
                    
                    await query.edit_message_text(
                        f"✅ User `{user_id}` approved and notified!\n\n"
                        "Use /admin to see more pending requests."
                    )
                else:
                    await query.edit_message_text("❌ Failed to approve user.")
            
            elif action == 'reject':
                # Reject the user
                success = self.db.reject_verification(user_id, admin_id)
                
                if success:
                    # Notify the user
                    try:
                        await context.bot.send_message(
                            chat_id=user_id,
                            text="❌ *Verification Rejected*\n\n"
                                 "Your verification request was rejected by admin.\n\n"
                                 "If you think this was a mistake, contact admin using /contact",
                            parse_mode='Markdown'
                        )
                    except Exception as e:
                        logger.error(f"Failed to notify user {user_id}: {e}")
                    
                    await query.edit_message_text(
                        f"❌ User `{user_id}` rejected and notified!\n\n"
                        "Use /admin to see more pending requests."
                    )
                else:
                    await query.edit_message_text("❌ Failed to reject user.")
            
            else:
                await query.edit_message_text("❌ Unknown action.")
                
        except Exception as e:
            logger.error(f"Verification callback error: {e}")
            await query.edit_message_text(f"❌ Error: {str(e)}")