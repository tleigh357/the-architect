"""One-shot, additive Noctavia server installer. Run --help for options."""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = json.loads((ROOT / 'noctavia.json').read_text(encoding='utf-8'))


def chunks(body, limit=1850):
    out, current = [], ''
    for line in body.splitlines():
        if len(line) > limit:
            raise ValueError('Lore line exceeds safe message size; split it in noctavia.json.')
        if len(current) + len(line) + 1 > limit:
            out.append(current.rstrip())
            current = ''
        current += line + '\n'
    if current.strip():
        out.append(current.rstrip())
    return out


def validate():
    names = set()
    for category in DATA['categories']:
        for spec in category['channels']:
            assert spec['name'] not in names, spec['name']
            names.add(spec['name'])
            for role in spec.get('access', category['access']) or []:
                assert role in DATA['roles'], role
    assert set(DATA['lore']) <= names
    for body in DATA['lore'].values():
        chunks(body)
    print(f"Validated: {len(DATA['roles'])} roles, {len(DATA['categories'])} categories, {len(names)} text channels, {len(DATA['lore'])} seeded lore/rules channels.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='Create resources in the target server; otherwise only validate the blueprint.')
    parser.add_argument('--guild-id', default=os.getenv('NOCTAVIA_GUILD_ID'), help='ID of your new Discord server.')
    args = parser.parse_args()
    validate()
    if not args.apply:
        print('Dry run: no Discord connection and no changes. Use --apply to install.')
        return
    if not args.guild_id or not str(args.guild_id).isdigit():
        parser.error('Set NOCTAVIA_GUILD_ID or supply --guild-id.')
    token = os.getenv('DISCORD_BOT_TOKEN')
    if not token:
        parser.error('Set DISCORD_BOT_TOKEN locally. Never share it in chat or commit it.')
    import discord
    guild_id = int(args.guild_id)
    path = ROOT / f'.noctavia-state-{guild_id}.json'
    state = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'roles': {}, 'categories': {}, 'channels': {}}
    def save(kind, name, resource):
        state[kind][name] = resource.id
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(state, indent=2), encoding='utf-8')
        tmp.replace(path)
    client = discord.Client(intents=discord.Intents.default(), allowed_mentions=discord.AllowedMentions.none())
    started = False
    failure = None

    async def install(guild):
        me = guild.me
        if me is None or not me.guild_permissions.administrator:
            raise RuntimeError('Grant this temporary setup bot Administrator before running; remove the bot after setup. Never grant this to RP roles.')
        roles = {}
        # Existing names are not silently reused: private permission targets must be known.
        for name, color in DATA['roles'].items():
            rid = state['roles'].get(name)
            role = guild.get_role(rid) if rid else None
            if role is not None and (role.name != name or role.permissions.administrator or role.managed):
                raise RuntimeError(f'Existing recorded role changed or is unsafe: {name}')
            if role is None:
                if any(r.name == name for r in guild.roles):
                    raise RuntimeError(f'Untracked role name already exists: {name}. Use a fresh server or resolve the collision manually.')
                role = await guild.create_role(name=name, colour=discord.Colour(int(color.lstrip('#'), 16)), permissions=discord.Permissions.none(), mentionable=False, reason='Noctavia initial setup')
                save('roles', name, role)
                print('Created role:', name, flush=True)
            roles[name] = role

        def overwrites(access, read_only=False):
            common = discord.PermissionOverwrite(view_channel=True, read_message_history=True, send_messages=not read_only)
            if read_only:
                common.create_public_threads = False
                common.create_private_threads = False
                common.send_messages_in_threads = False
            out = {guild.default_role: common if access is None else discord.PermissionOverwrite(view_channel=False)}
            if access is not None:
                out.update({roles[r]: common for r in access})
            out[roles['Staff']] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, create_public_threads=True, create_private_threads=True, send_messages_in_threads=True)
            out[me] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
            return out

        channels = {}
        for category in DATA['categories']:
            name = category['name']
            rid = state['categories'].get(name)
            existing = guild.get_channel(rid) if rid else None
            if existing is not None:
                if not isinstance(existing, discord.CategoryChannel) or existing.name != name:
                    raise RuntimeError(f'Recorded category changed: {name}')
                cat = existing
            else:
                if any(c.name == name for c in guild.categories):
                    raise RuntimeError(f'Untracked category name exists: {name}')
                cat = await guild.create_category(name, overwrites=overwrites(category['access']), reason='Noctavia initial setup')
                save('categories', name, cat)
                print('Created category:', name, flush=True)
            for spec in category['channels']:
                cname = spec['name']
                access = spec.get('access', category['access'])
                expected = overwrites(access, spec.get('read_only', False))
                rid = state['channels'].get(cname)
                existing = guild.get_channel(rid) if rid else None
                if existing is not None:
                    if not isinstance(existing, discord.TextChannel) or existing.name != cname or existing.category_id != cat.id:
                        raise RuntimeError(f'Recorded channel changed: {cname}')
                    if existing.overwrites != expected or existing.is_nsfw() != spec.get('age_restricted', False):
                        raise RuntimeError(f'Permission or age restriction changed: {cname}. Review manually before resuming; no content posted.')
                    channel = existing
                else:
                    if any(c.name == cname for c in cat.channels):
                        raise RuntimeError(f'Untracked channel already exists: {name}/{cname}')
                    channel = await guild.create_text_channel(cname, category=cat, overwrites=expected, nsfw=spec.get('age_restricted', False), topic='Noctavia • ' + ('Development lore / notices' if spec.get('read_only') else 'Roleplay and worldbuilding'), reason='Noctavia initial setup')
                    save('channels', cname, channel)
                    print('Created channel:', cname, flush=True)
                channels[cname] = channel
        # Verify all channel access maps before sending anything, including on a resumed run.
        for category in DATA['categories']:
            for spec in category['channels']:
                cname = spec['name']
                access = spec.get('access', category['access'])
                actual = channels[cname].overwrites
                expected = overwrites(access, spec.get('read_only', False))
                if actual != expected:
                    raise RuntimeError(f'Unexpected channel permission map for {cname}; no lore posted.')
        for name, body in DATA['lore'].items():
            channel = channels[name]
            parts = chunks(body)
            existing = set()
            async for message in channel.history(limit=1000):
                if message.author.id == client.user.id:
                    existing.add(message.content)
            for i, part in enumerate(parts, 1):
                digest = hashlib.sha256(part.encode()).hexdigest()[:12]
                content = f'{part}\n\n-# Noctavia setup • {name} • {i}/{len(parts)} • {digest}'
                if content not in existing:
                    await channel.send(content, allowed_mentions=discord.AllowedMentions.none())
            print('Seeded lore:', name, flush=True)
        print('Installation finished. Assign roles manually, audit permissions, remove setup bot, and approve canon before opening.', flush=True)

    @client.event
    async def on_ready():
        nonlocal started, failure
        if started:
            return
        started = True
        try:
            guild = client.get_guild(guild_id)
            if guild is None:
                raise RuntimeError('Bot is not in that server. Check the server ID and installation.')
            print(f'Target: {guild.name} ({guild.id})', flush=True)
            await install(guild)
        except Exception as exc:
            failure = exc
        finally:
            await client.close()

    async def run():
        async with client:
            await client.start(token)
    asyncio.run(run())
    if failure:
        raise failure

if __name__ == '__main__':
    main()
