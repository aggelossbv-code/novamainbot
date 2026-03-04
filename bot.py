import discord
from discord.ext import commands
from discord import app_commands
from discord.ui import Button, View, Modal, TextInput
import aiohttp
from aiohttp import web
import asyncio
import json
import hashlib
import secrets
from datetime import datetime, timedelta
import sqlite3
from typing import Optional
import os

# Bot configuration
DISCORD_TOKEN = os.environ.get('DISCORD_TOKEN', "MTQ3ODc1MTY0OTM3MDQ3MjU4OQ.GTE7M5.xjx2sevhTXzZKXRbxn8P1FoNyR6Mw00eW2sryM")
GUILD_ID = int(os.environ.get('GUILD_ID', 1058795236677144617))
ADMIN_ROLE_ID = int(os.environ.get('ADMIN_ROLE_ID', 1478766224971272192))
API_PORT = int(os.environ.get('PORT', 8080))
API_SECRET = os.environ.get('API_SECRET', secrets.token_hex(32))

# Database setup
def init_db():
    conn = sqlite3.connect('licenses.db')
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS licenses
                 (license_key TEXT PRIMARY KEY,
                  discord_id INTEGER,
                  username TEXT,
                  hwid TEXT,
                  created_at TEXT,
                  expires_at TEXT,
                  last_login TEXT,
                  is_active INTEGER DEFAULT 1)''')
    conn.commit()
    conn.close()

init_db()

# Discord Bot Setup
intents = discord.Intents.default()
intents.message_content = True
intents.members = True
bot = commands.Bot(command_prefix='!', intents=intents)

# License management functions
def generate_license_key():
    """Generate a unique license key"""
    return f"NOVA-{secrets.token_hex(8).upper()}"

def hash_hwid(hwid: str) -> str:
    """Hash HWID for security"""
    return hashlib.sha256(hwid.encode()).hexdigest()

def create_license(discord_id: int, username: str, days: int = 30) -> str:
    """Create a new license"""
    conn = sqlite3.connect('licenses.db')
    c = conn.cursor()
    
    license_key = generate_license_key()
    created_at = datetime.now().isoformat()
    expires_at = (datetime.now() + timedelta(days=days)).isoformat()
    
    c.execute('''INSERT INTO licenses (license_key, discord_id, username, created_at, expires_at)
                 VALUES (?, ?, ?, ?, ?)''',
              (license_key, discord_id, username, created_at, expires_at))
    conn.commit()
    conn.close()
    
    return license_key

def verify_license(username: str, password: str, license_key: str, hwid: str) -> dict:
    """Verify license and bind HWID"""
    conn = sqlite3.connect('licenses.db')
    c = conn.cursor()
    
    c.execute('SELECT * FROM licenses WHERE license_key = ?', (license_key,))
    result = c.fetchone()
    
    if not result:
        conn.close()
        return {"success": False, "message": "Invalid license key"}
    
    license_data = {
        "license_key": result[0],
        "discord_id": result[1],
        "username": result[2],
        "hwid": result[3],
        "created_at": result[4],
        "expires_at": result[5],
        "last_login": result[6],
        "is_active": result[7]
    }
    
    # Check if license is active
    if not license_data["is_active"]:
        conn.close()
        return {"success": False, "message": "License has been disabled"}
    
    # Check if license is expired
    expires_at = datetime.fromisoformat(license_data["expires_at"])
    if datetime.now() > expires_at:
        conn.close()
        return {"success": False, "message": "License has expired"}
    
    # Check HWID binding
    hashed_hwid = hash_hwid(hwid)
    if license_data["hwid"] is None:
        # First time login - bind HWID
        c.execute('UPDATE licenses SET hwid = ?, last_login = ? WHERE license_key = ?',
                  (hashed_hwid, datetime.now().isoformat(), license_key))
        conn.commit()
        conn.close()
        return {"success": True, "message": "License verified and HWID bound", "expires_at": license_data["expires_at"]}
    elif license_data["hwid"] != hashed_hwid:
        conn.close()
        return {"success": False, "message": "HWID mismatch - license bound to another PC"}
    
    # Update last login
    c.execute('UPDATE licenses SET last_login = ? WHERE license_key = ?',
              (datetime.now().isoformat(), license_key))
    conn.commit()
    conn.close()
    
    return {"success": True, "message": "License verified", "expires_at": license_data["expires_at"]}

def delete_license(license_key: str) -> bool:
    """Delete a license"""
    conn = sqlite3.connect('licenses.db')
    c = conn.cursor()
    c.execute('DELETE FROM licenses WHERE license_key = ?', (license_key,))
    deleted = c.rowcount > 0
    conn.commit()
    conn.close()
    return deleted

def reset_hwid(license_key: str) -> bool:
    """Reset HWID for a license"""
    conn = sqlite3.connect('licenses.db')
    c = conn.cursor()
    c.execute('UPDATE licenses SET hwid = NULL WHERE license_key = ?', (license_key,))
    updated = c.rowcount > 0
    conn.commit()
    conn.close()
    return updated

def get_license_info(license_key: str) -> Optional[dict]:
    """Get license information"""
    conn = sqlite3.connect('licenses.db')
    c = conn.cursor()
    c.execute('SELECT * FROM licenses WHERE license_key = ?', (license_key,))
    result = c.fetchone()
    conn.close()
    
    if not result:
        return None
    
    return {
        "license_key": result[0],
        "discord_id": result[1],
        "username": result[2],
        "hwid": result[3],
        "created_at": result[4],
        "expires_at": result[5],
        "last_login": result[6],
        "is_active": result[7]
    }

def get_all_licenses() -> list:
    """Get all licenses"""
    conn = sqlite3.connect('licenses.db')
    c = conn.cursor()
    c.execute('SELECT * FROM licenses ORDER BY created_at DESC')
    results = c.fetchall()
    conn.close()
    
    licenses = []
    for result in results:
        licenses.append({
            "license_key": result[0],
            "discord_id": result[1],
            "username": result[2],
            "hwid": result[3],
            "created_at": result[4],
            "expires_at": result[5],
            "last_login": result[6],
            "is_active": result[7]
        })
    return licenses

# Modals for input
class GenerateLicenseModal(Modal, title="Generate License"):
    user_id = TextInput(label="User ID", placeholder="Enter Discord User ID", required=True)
    days = TextInput(label="Days Valid", placeholder="Enter number of days (default: 30)", required=False, default="30")
    
    async def on_submit(self, interaction: discord.Interaction):
        try:
            user_id = int(self.user_id.value)
            days = int(self.days.value) if self.days.value else 30
            
            user = await interaction.guild.fetch_member(user_id)
            if not user:
                await interaction.response.send_message("❌ User not found!", ephemeral=True)
                return
            
            license_key = create_license(user.id, str(user), days)
            
            embed = discord.Embed(
                title="✅ License Generated",
                description=f"License created for {user.mention}",
                color=discord.Color.green()
            )
            embed.add_field(name="License Key", value=f"```{license_key}```", inline=False)
            embed.add_field(name="Valid For", value=f"{days} days", inline=True)
            embed.add_field(name="Expires", value=f"<t:{int((datetime.now() + timedelta(days=days)).timestamp())}:R>", inline=True)
            
            await interaction.response.send_message(embed=embed, ephemeral=True)
            
            # DM the user their license
            try:
                dm_embed = discord.Embed(
                    title="🔑 Your Nova License",
                    description="Your license key has been generated!",
                    color=discord.Color.purple()
                )
                dm_embed.add_field(name="License Key", value=f"```{license_key}```", inline=False)
                dm_embed.add_field(name="Valid For", value=f"{days} days", inline=False)
                dm_embed.set_footer(text="Keep this key safe and don't share it with anyone!")
                await user.send(embed=dm_embed)
            except:
                pass
        except ValueError:
            await interaction.response.send_message("❌ Invalid input! Please enter valid numbers.", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"❌ Error: {str(e)}", ephemeral=True)

class DeleteLicenseModal(Modal, title="Delete License"):
    license_key = TextInput(label="License Key", placeholder="Enter license key to delete", required=True)
    
    async def on_submit(self, interaction: discord.Interaction):
        if delete_license(self.license_key.value):
            await interaction.response.send_message(f"✅ License `{self.license_key.value}` has been deleted!", ephemeral=True)
        else:
            await interaction.response.send_message(f"❌ License `{self.license_key.value}` not found!", ephemeral=True)

class ResetHWIDModal(Modal, title="Reset HWID"):
    license_key = TextInput(label="License Key", placeholder="Enter license key to reset HWID", required=True)
    
    async def on_submit(self, interaction: discord.Interaction):
        if reset_hwid(self.license_key.value):
            await interaction.response.send_message(f"✅ HWID reset for license `{self.license_key.value}`!", ephemeral=True)
        else:
            await interaction.response.send_message(f"❌ License `{self.license_key.value}` not found!", ephemeral=True)

class CheckLicenseModal(Modal, title="Check License"):
    license_key = TextInput(label="License Key", placeholder="Enter license key to check", required=True)
    
    async def on_submit(self, interaction: discord.Interaction):
        license_data = get_license_info(self.license_key.value)
        
        if not license_data:
            await interaction.response.send_message("❌ License not found!", ephemeral=True)
            return
        
        expires_at = datetime.fromisoformat(license_data["expires_at"])
        is_expired = datetime.now() > expires_at
        
        embed = discord.Embed(
            title="🔍 License Information",
            color=discord.Color.red() if is_expired else discord.Color.green()
        )
        embed.add_field(name="License Key", value=f"```{license_data['license_key']}```", inline=False)
        embed.add_field(name="User", value=license_data['username'], inline=True)
        embed.add_field(name="Status", value="🔴 Expired" if is_expired else "🟢 Active", inline=True)
        embed.add_field(name="HWID Bound", value="✅ Yes" if license_data['hwid'] else "❌ No", inline=True)
        embed.add_field(name="Created", value=f"<t:{int(datetime.fromisoformat(license_data['created_at']).timestamp())}:R>", inline=True)
        embed.add_field(name="Expires", value=f"<t:{int(expires_at.timestamp())}:R>", inline=True)
        if license_data['last_login']:
            embed.add_field(name="Last Login", value=f"<t:{int(datetime.fromisoformat(license_data['last_login']).timestamp())}:R>", inline=True)
        
        await interaction.response.send_message(embed=embed, ephemeral=True)

# Menu View with Buttons
class LicenseMenuView(View):
    def __init__(self):
        super().__init__(timeout=None)
    
    @discord.ui.button(label="Generate License", style=discord.ButtonStyle.green, emoji="➕", row=0)
    async def generate_button(self, interaction: discord.Interaction, button: Button):
        if ADMIN_ROLE_ID not in [role.id for role in interaction.user.roles]:
            await interaction.response.send_message("❌ You don't have permission to use this!", ephemeral=True)
            return
        await interaction.response.send_modal(GenerateLicenseModal())
    
    @discord.ui.button(label="Delete License", style=discord.ButtonStyle.red, emoji="🗑️", row=0)
    async def delete_button(self, interaction: discord.Interaction, button: Button):
        if ADMIN_ROLE_ID not in [role.id for role in interaction.user.roles]:
            await interaction.response.send_message("❌ You don't have permission to use this!", ephemeral=True)
            return
        await interaction.response.send_modal(DeleteLicenseModal())
    
    @discord.ui.button(label="Reset HWID", style=discord.ButtonStyle.blurple, emoji="🔄", row=0)
    async def reset_button(self, interaction: discord.Interaction, button: Button):
        if ADMIN_ROLE_ID not in [role.id for role in interaction.user.roles]:
            await interaction.response.send_message("❌ You don't have permission to use this!", ephemeral=True)
            return
        await interaction.response.send_modal(ResetHWIDModal())
    
    @discord.ui.button(label="Check License", style=discord.ButtonStyle.gray, emoji="🔍", row=1)
    async def check_button(self, interaction: discord.Interaction, button: Button):
        await interaction.response.send_modal(CheckLicenseModal())
    
    @discord.ui.button(label="List All Licenses", style=discord.ButtonStyle.gray, emoji="📋", row=1)
    async def list_button(self, interaction: discord.Interaction, button: Button):
        if ADMIN_ROLE_ID not in [role.id for role in interaction.user.roles]:
            await interaction.response.send_message("❌ You don't have permission to use this!", ephemeral=True)
            return
        
        licenses = get_all_licenses()
        
        if not licenses:
            await interaction.response.send_message("📋 No licenses found!", ephemeral=True)
            return
        
        # Create pages (10 licenses per page)
        pages = []
        for i in range(0, len(licenses), 10):
            embed = discord.Embed(
                title=f"📋 All Licenses (Page {i//10 + 1}/{(len(licenses)-1)//10 + 1})",
                color=discord.Color.blue()
            )
            
            for license_data in licenses[i:i+10]:
                expires_at = datetime.fromisoformat(license_data["expires_at"])
                is_expired = datetime.now() > expires_at
                status = "🔴 Expired" if is_expired else "🟢 Active"
                hwid_status = "✅" if license_data['hwid'] else "❌"
                
                embed.add_field(
                    name=f"{license_data['license_key']}",
                    value=f"User: {license_data['username']}\nStatus: {status} | HWID: {hwid_status}\nExpires: <t:{int(expires_at.timestamp())}:R>",
                    inline=False
                )
            
            pages.append(embed)
        
        await interaction.response.send_message(embed=pages[0], ephemeral=True)

# Discord Commands
@bot.event
async def on_ready():
    print(f'{bot.user} has connected to Discord!')
    print(f'API Secret: {API_SECRET}')
    print(f'API running on port {API_PORT}')
    try:
        # Sync commands globally
        synced = await bot.tree.sync()
        print(f"Synced {len(synced)} command(s) globally")
        
        # Also sync to specific guild for faster updates
        guild = discord.Object(id=GUILD_ID)
        bot.tree.copy_global_to(guild=guild)
        await bot.tree.sync(guild=guild)
        print(f"Synced commands to guild {GUILD_ID}")
    except Exception as e:
        print(f"Failed to sync commands: {e}")

@bot.tree.command(name="menu", description="Open the license management menu")
async def menu(interaction: discord.Interaction):
    """Open the license management menu"""
    try:
        print(f"Menu command called by {interaction.user}")
        embed = discord.Embed(
            title="🔑 Nova License Management",
            description="Select an option below to manage licenses:",
            color=discord.Color.purple()
        )
        embed.add_field(name="➕ Generate License", value="Create a new license key for a user", inline=False)
        embed.add_field(name="🗑️ Delete License", value="Permanently delete a license key", inline=False)
        embed.add_field(name="🔄 Reset HWID", value="Reset HWID binding for a license", inline=False)
        embed.add_field(name="🔍 Check License", value="View detailed license information", inline=False)
        embed.add_field(name="📋 List All Licenses", value="View all licenses in the database", inline=False)
        embed.set_footer(text="Nova KeyAuth System")
        
        view = LicenseMenuView()
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        print("Menu sent successfully")
    except Exception as e:
        print(f"Error in menu command: {e}")
        import traceback
        traceback.print_exc()
        try:
            await interaction.response.send_message(f"❌ Error: {str(e)}", ephemeral=True)
        except:
            pass

# Web API for license verification
async def handle_verify(request):
    """Handle license verification requests"""
    try:
        data = await request.json()
        
        # Check API secret
        if data.get('api_secret') != API_SECRET:
            return web.json_response({"success": False, "message": "Invalid API secret"}, status=401)
        
        username = data.get('username', '')
        password = data.get('password', '')
        license_key = data.get('license', '')
        hwid = data.get('hwid', '')
        
        if not all([username, license_key, hwid]):
            return web.json_response({"success": False, "message": "Missing required fields"}, status=400)
        
        result = verify_license(username, password, license_key, hwid)
        return web.json_response(result)
    
    except Exception as e:
        return web.json_response({"success": False, "message": str(e)}, status=500)

async def start_api():
    """Start the web API"""
    app = web.Application()
    app.router.add_post('/verify', handle_verify)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, '0.0.0.0', API_PORT)
    await site.start()
    print(f"API server started on port {API_PORT}")

async def main():
    """Main function to run both bot and API"""
    async with bot:
        bot.loop.create_task(start_api())
        await bot.start(DISCORD_TOKEN)

if __name__ == "__main__":
    asyncio.run(main())
