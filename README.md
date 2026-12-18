<table>
  <tr>
    <td><img src="./assets/anon.png" alt="anon cover art" width="150"></td>
    <td>
      <h1>anon</h1>
      a discord bot that reposts messages through webhooks using the sender’s display name and avatar.
    </td>
  </tr>
</table>

## quick example

<img src="./assets/showcase.gif" alt="anon reposting messages in discord" width="800">

as a server admin, exempt a role (if you want to) and turn on the relay for the rest of the server.

```text
;anon wl add @moderators
;anon on
```

use `;anon wl list` to see who's exempt and `;anon wl remove @moderators` to
remove the role. `;anon off` stops the relay and keeps your whitelist.

## features 

message order preserved queueing, whitelist (message relay exemptions) for users & roles  

## running locally

you'll need python 3.10+ and a discord bot with **message content intent** enabled.
copy [`.env.example`](./.env.example) to `.env` and set `BOT_TOKEN`.

```sh
python -m pip install -r requirements.txt
python run.py
```
