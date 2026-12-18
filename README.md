<table>
  <tr>
    <td><img src="./assets/anon.png" alt="anon cover art" width="150"></td>
    <td>
      <h1>anon</h1>
      a discord bot that reposts messages through webhooks using the sender’s display name and avatar.
    </td>
  </tr>
</table>

## commands

only server admins can use these commands. the default prefix is `;`.

<table>
  <tr><td>anon on</td><td>enable reposts across the server</td></tr>
  <tr><td>anon off</td><td>stop reposts without clearing the whitelist</td></tr>
  <tr><td>anon wl add @member</td><td>exempt a member or role from reposts</td></tr>
  <tr><td>anon wl remove @member</td><td>remove a member or role from the whitelist</td></tr>
  <tr><td>anon wl list</td><td>see who's exempt and who added them</td></tr>
</table>

## features 

message order preserved queueing, whitelist (message relay exemptions) for users & roles  

## running locally

you'll need python 3.10+ and a discord bot with **message content intent** enabled.
copy [`.env.example`](./.env.example) to `.env` and set `BOT_TOKEN`.

```sh
python -m pip install -r requirements.txt
python run.py
```
