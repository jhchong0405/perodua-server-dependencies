# Server setup

Client Stable UIUX v1.2.2 on Ubuntu 24.04 amd64 servers with sudo and internet access:

- **DB server**: PostgreSQL 16.
- **App server**: Odoo and web containers, pulled from `perodua-deploy.novutal.com`.
- **ISS-Oracle API** (separate): the HTTP service in front of the Oracle EBS
  database, also pulled from there. See [ISS-Oracle API](#iss-oracle-api).
- **RP adapter** (separate): the RP integration gateway's read-only command line
  for the Oracle EBS database (health check, survey, exports), also pulled from
  there. See [RP adapter](#rp-adapter).
- **Oracle Field Browser** (separate): the web tool for the integration work (the
  Oracle EBS objects, the RP database, the RP-to-Oracle mapping and a SQL
  console), also pulled from there. See [Oracle Field Browser](#oracle-field-browser).
- **RP service** (separate): the read-only RP pages with their own database
  beside the App, also pulled from there. See [RP service](docs/rp-service.md).

Both can also run on one server: do steps 2 and 3 on that server. With two
servers, allow **App → DB port 5432**. Browsers need **App port 8110**.

The steps below create a **fresh UAT system** with an empty database.
To restore an existing database instead, see [From a backup](#from-a-backup).
An App server that runs v1.2.1 keeps its data through a module upgrade: see
[Upgrade an App server to v1.2.2](#upgrade-an-app-server-to-v122).
A server on v1.0.3 to v1.0.8 must first move to v1.2.1, with the `scripts`
folder of kit commit `07af48b` (that folder pins v1.2.1): see
[From an earlier release](#from-an-earlier-release).
A system set up with v1.0.0 to v1.0.2 cannot keep its data: download this
version on the App server and run a [reset](#stop-start-and-reset) there. The DB
server needs no step.

`deploy-app.sh` also has a second line: **demo-uiux**, the demo line with the
sign-in hub, in its own block. A directory runs one line, the one of its first
deployment. This kit version pins the grey release `demo-uiux-grey-v0.56.1`
of that line. See [The demo-uiux line](#the-demo-uiux-line).

## What v1.2.2 changes

v1.2.2 (revision `ecd96649`) has the changes of v1.2.1 (revision `0d4d1aec`)
and the ones below: the 61 merges of the app master from 11 to 27 October 2026.
Some of the merges change only CI or the demo-uiux line. The Odoo modules of
v1.2.2 are not those of v1.2.1: its image has 34 `perodua_*` modules, and
`perodua_access` is new. Thus `deploy-app.sh --upgrade` runs a **module
upgrade** (`-u`) on the database, after a backup of the database and the
attachments. The steps are in
[Upgrade an App server to v1.2.2](#upgrade-an-app-server-to-v122). The upgrade
changes some data of a v1.2.1 system: count that data before the upgrade (see
"The data that the upgrade changes" in its "Before you start").

- **The sign-in hub uses OpenID Connect** (app PR #1498). stgiss is the
  sign-in hub and an OpenID Connect provider (`/uiux/api/oidc/`), for the
  module names (`stgissrp`, `stgisssp`, `stgisscp`) and for WOM and TMS. A
  module name sends the user to stgiss, as before. stgiss sends back a
  signed id_token in place of the one-time ticket of v1.0.5 to v1.2.1. The
  users see the same pages.
- **The ticket is only a way back.** The Odoo system parameter
  `perodua_client_stable.module_signin` selects how the module names sign in:
  `oidc` (also when it is not set) or `ticket` (the hand-over of v1.0.5 to
  v1.2.1). Set `ticket` only to go back without a new deployment. Odoo reads
  the value at each request: no restart is necessary. Any other value stops
  the sign-in on the module names with an error page. The ticket stays until
  after SIT: app issue #1658 then removes it.
- **A binding cookie.** On stgiss and on each module name, a session counts
  as signed in only with its cookie `__Host-perodua_bind_<env>`. `<env>` is
  the path of `PUBLIC_BASE_URL`, such as `dev` for `/dev` (`root` without a
  path). Thus every user signs in one time after the upgrade. The web image of
  v1.2.2 gives this cookie the path `/`. With the web image of another
  release, nobody can work: `deploy-app.sh` pins the two images of one
  revision.
- **The front.** A WAF, F5 or another front must keep this cookie as it is,
  and pass the `Origin` and `Sec-Fetch-*` headers unchanged. Otherwise nobody
  can sign in. See
  [Behind a WAF or another front proxy](#behind-a-waf-or-another-front-proxy).
- **WOM and TMS sign in at stgiss.** The hub knows two clients when the Odoo
  system parameter `perodua_client_stable.oidc_clients` is not set:

  | Client | Address | Sign-in, sign-out and back-channel logout addresses |
  | --- | --- | --- |
  | `wom` (WOM) | `https://stgisswom.perodua.com.my` | `/signin-oidc`, `/signout-callback-oidc`, `/backchannel-logout` |
  | `tms` (TMS) | `https://stgisstms.perodua.com.my` | `/signin-oidc`, `/signout-callback-oidc`, `/backchannel-logout` |

  The issuer is `PUBLIC_BASE_URL` followed by `/uiux/api/oidc`, such as
  `https://stgiss.perodua.com.my/dev/uiux/api/oidc`. The App server must reach
  the WOM and TMS servers on port 443: a sign-out on stgiss sends them a
  back-channel logout. The WOM and TMS servers must reach stgiss on port 443.
  When the App server cannot resolve their names, or does not trust their
  certificate, the Odoo container needs an `extra_hosts` entry or a CA bundle:
  this kit sets neither. See
  [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#sign-in-once-on-stgiss-v105).
- **Outgoing email** (app PR #1442). v1.2.2 is the first release that sends
  email. It stays off until you configure it: see
  [Outgoing email](#outgoing-email-v122-or-later).
- **The Users page** (app issue #1434). RESOURCES PLANNING (MASTER) has a new
  menu Administration, with Audit Trail and Users. Users shows only to system
  administrators and Access Administrators, and Audit Trail only to system
  administrators and Audit Trail Viewers. On the Users page, an administrator
  makes a user with a role and, as an option, an access end date. The system
  sends the user a temporary password by email. Without outgoing email, Save
  makes the account but sends no email, and Reset password, Resend and
  Activate stay off. With `MAIL_REDIRECT_TO`, these emails go to the test
  address, not to the user.
- **Sign-in rules** (app PR #1448). A wrong password 3 times locks an account
  (5 times in v1.2.1). Another administrator unlocks it. A password that
  another person sets is temporary: the user must change it at the first
  sign-in, and it expires after 72 hours. A new password has at least 10
  characters, a letter and a digit, and not the username. A password set as
  superuser stays as it is: the UAT administrators keep the password
  "perodua". An account with an access end date stops at 23:59 Malaysia time
  of that day. The upgrade gives no account an end date or a temporary
  password.
- **Access roles, with enforcement off** (app issues #1435 and #1438). The
  new module `perodua_access` holds an access tree, roles and grants, and a
  log of the access denials. The system parameter `perodua.access.enforce`
  stays `off`, so the roles change the rights of no user. `on` is refused in
  this release. The Roles page is not on this line, and the Users page shows
  no Access roles field. Do not change this parameter in the database or as
  superuser: only the switch of the app changes it, with the password and an
  audit line.
- **The fixes of Test Outcome 10.12** (app PR #1601, 40 work packages). Among
  them:
  - lists, forms, line tables and prints show numbers with thousands commas;
  - a date is a day of the company time zone (Kuala Lumpur), also for a user
    without a time zone;
  - Products has a Model tab and Print Barcode (a 50 x 25 mm label with a
    barcode or a QR code);
  - an order line in a Package UOM takes the package price of the price rule
    with that Package UOM, and the order line tables have no Unit column;
  - Save of a new warehouse adds no parts: Load Warehouse Parts lists the
    open parts to tick and add, and New takes a Branch code;
  - the Proforma Invoice prints the CIPL AIR layout, and the Commercial
    Invoice prints the four CIPL parts in the SEA or AIR layout.
- **The fixes of Test Outcome 10.15** (app PR #1655, 53 work packages). Among
  them:
  - quantity cells, boxes and prints show whole numbers, and a quantity box
    refuses a decimal point;
  - Products shows the tabs 02 Sales and 03 Purchasing. A changed field of a
    part keeps dated values, with a Start date and an End date;
  - a part route (Part Routing) has its days, a transporter, and its
    customers or suppliers. A job order takes a Part route;
  - a Manual PO takes the delivery information of a Sales Order, and Confirm
    makes the IDDIs of its IDDI parts;
  - a campaign has one Currency, and Campaign prices show the Package UOM
    only;
  - Currencies, Parts Categories and Customer Type have a Start date and an
    End date. A read-only Status follows them, and the Active checkbox is
    gone.
- **The fixes of Test Outcome 10.22** (app PR #1860, 70 work packages). Most
  of them change pages of this line. Among them:
  - each list ends with Updated By and Updated Date;
  - calendars have the tabs General, Working time, Off day and Special hour.
    A calendar uses only the holidays on its own Holiday lines, and each
    Holiday line has a Status with Submit, Approve and Reject;
  - on a fixed price rule, Price discount is an amount: Price is Selling
    price minus Price discount;
  - the Document Type list of a warehouse has no INVOICE, DTS and TDI, and
    it has new types. A new order with an order type takes the number of the
    branch row of its warehouse when there is one, such as
    `SO-<branch>-YYYY-NNNN`;
  - Products: Box size is a list of four sizes, and there are Basic unit of
    measure, one Sales tax, Supplier Lead Time and a Model code list;
  - SPIS, SPPS and SPN keep their Document No, and Version is a list. A
    product has one Final Approved document of each type;
  - Confirm of a packing list gives each item a Box No;
  - the monthly ECC / ECCT job (below).

  Some of these fixes change pages that this line does not show (Forecast,
  MVP, IDDI, Public Holiday, ECC and ECCT Generation): they do not show
  here.
- **The monthly ECC / ECCT job.** The scheduled action
  `perodua_supplier_execution.cron_supplier_half_month_cycle` is on in a
  v1.2.1 system that `--init-db` set up, and the upgrade keeps its on/off
  flag. The upgrade changes its name to "Perodua: Supplier ECC / ECCT Monthly
  Cycle". v1.2.1 ran it on the 1st and the 16th of each month, for half a
  month. v1.2.2 runs it once a month, on the 1st, for the whole month before.
  That run:
  - puts the IDDIs that became Closed or Frozen in that month on ECC POs,
    one for each supplier and warehouse. The upgrade gives each Closed or
    Frozen IDDI a Closed / Frozen Date. An IDDI that became Closed or Frozen
    before that month and is on no ECC PO does not go on a PO;
  - takes the unit price of an ECC PO line from the PROMISE supplier price
    first, and from the part Cost only without a valid PROMISE price;
  - puts the job orders of that month that can go on a PO on Draft ECCT POs,
    one for each transporter;
  - sends these POs to EBS. The call is a mock while the system parameter
    `perodua_integration.mode` is not `live` (a value of
    `perodua_integration.mode.SYSTEM` comes first).

  Its first run after the upgrade is on the next 1st, for the whole month
  before.
- **New scheduled actions.** The upgrade shows them as
  `Cron jobs new with this release: ...`:

  | Scheduled action | State | What it does |
  | --- | --- | --- |
  | `perodua_master_data.cron_perodua_apply_planned_part_values` | on | At 00:05 each day, it writes on each part the planned value whose Start date has come. The upgrade plans no value. |
  | `perodua_audit_security.cron_perodua_end_expired_access` | on | At 00:05 each day, it deactivates the accounts whose access end date has passed. |
  | `perodua_audit_security.cron_perodua_credentials_mail_cleanup` | on | Every 15 minutes, it deletes a failed or old credentials email, so that no kept email holds a password. |
  | `perodua_access.cron_perodua_access_apply_groups` | on | It gives the users of an access role the groups of the role. No user has a role after the upgrade. |
  | `perodua_access.cron_perodua_access_denial_cleanup` | on | At 02:30 each day, it deletes the access denial log rows older than 183 days. |
  | `perodua_supplier_execution.cron_perodua_inbound_job_orders` | off | The 17:00 Job Order Inbound run. This line has no Job Order Inbound page. |

  None of them sends mail.
- **Other changes.** A dark mode (the sun and moon button beside the user
  name), a light blue background and a colour for each workspace card. On a
  large warehouse, a save of one Warehouse Parts row takes 0.2 seconds, not
  37 seconds. The IHC / Eng Order pages read IHP / Eng Order. A system
  administrator gets the Non-OEM BOM rights. The user `planner` gets the
  Sales right All Documents (owner answer N2 = C).
- **Only from v1.2.1.** A server on an earlier release must first move to
  v1.2.1: see [From an earlier release](#from-an-earlier-release).

A fresh UAT system is set up as before, with `deploy-app.sh --init-db`.

## What v1.2.1 changes

v1.2.1 (revision `0d4d1aec`) has the changes of v1.2.0 (revision `09d8c712`)
and the corrections below. It changes the Odoo modules, the menus and the web
page. Its modules are not those of v1.0.3 to v1.0.8, so
`deploy-app.sh --upgrade` runs a **module upgrade** (`-u`) on the database,
after a backup of the database and the attachments. The kit of v1.2.1 has the
steps (see [From an earlier release](#from-an-earlier-release)).

- **Four workspaces,** from the menu arrangement of Outcome 0930: RESOURCES
  PLANNING (MASTER), RESOURCES PLANNING (OPERATION), CUSTOMER PORTAL and
  SUPPLIER PORTAL. They take the place of the three modules of v1.0.8
  (Perodua SPD, Customer Portal, Supplier Portal).
- **What each host name shows:**

  | Host name | Shows |
  | --- | --- |
  | `stgissrp.perodua.com.my` | Master and Operation (the two RESOURCES PLANNING workspaces) |
  | `stgisssp.perodua.com.my` | Supplier Portal |
  | `stgisscp.perodua.com.my` | Customer Portal |
  | `stgiss.perodua.com.my` | The sign-in only, then a card for each workspace |
  | Any other name, such as `127.0.0.1` or `localhost` (SSH tunnel) | All four |

  The host names, the sign-in hand-over, `PUBLIC_BASE_URL` and the HTTPS
  routes stay as in v1.0.5 to v1.0.8. The host table
  (`perodua_client_stable.hosts`) keeps its codes `rp`, `sp` and `cp`; `rp`
  now names the two RESOURCES PLANNING workspaces.
- **Each card of stgiss opens its own workspace** (new in v1.2.1). The card
  RESOURCES PLANNING (MASTER) opens `stgissrp` on a page of MASTER, and the
  card RESOURCES PLANNING (OPERATION) opens it on a page of OPERATION. With
  v1.2.0 both cards opened the "Workspaces" page of `stgissrp`. The left rail
  and the links to the other workspaces do the same. The SUPPLIER PORTAL and
  CUSTOMER PORTAL cards open `stgisssp` and `stgisscp` as before.
- **Every workspace icon draws** (new in v1.2.1). With v1.2.0 the card and the
  rail entry of RESOURCES PLANNING (OPERATION) showed the letter "R" in place
  of its icon.
- **The Odoo modules change.** Every `perodua_*` module of the release has a
  new version. Three modules are retired, and the upgrade uninstalls them:
  `perodua_hw_sim`, `perodua_supplier_transport_ext` and
  `perodua_warehouse_ext`, with their pages, in every module upgrade. When the
  upgrade check finds data of these modules (a retired-data count that is not
  0), the upgrade runs only with `--drop-retired-data`, after the owner agreed,
  because the uninstall deletes that data. After the
  upgrade, v1.0.8 and earlier cannot run on the database: the only way back is
  the backup, before users write data with v1.2.1.
- **Only from v1.0.5 to v1.0.8.** A server on v1.0.3 or v1.0.4 had to move
  to v1.0.8 first, with the `scripts` folder of kit commit `8867545`: see
  [From an earlier release](#from-an-earlier-release). The scripts of v1.2.1
  do not upgrade a server that runs v1.2.0: they take only v1.0.5 to v1.0.8.
- **Owner decisions that the upgrade applies:**
  - **ECC purchase orders (decision D10 = A, accepted).** When the IDDIs of an
    ECC purchase order already received its goods, the upgrade cancels the
    open moves of the second receipt that the order raised. A validated
    receipt stays as it is. When the database has ECC purchase orders,
    `module-upgrade.log` has a line that contains `perodua_rp 1.21:`.
  - **Personas (decision D8 = A).** `planner` gets the group Non-OEM BOM
    Maintainer. `sop` gets the groups Geographical Zone Maintainer and RPPC
    DIO Publisher. No persona is archived or deleted.
- **Two order types are back.** v1.2.1 has the order types Export Order and
  IHC / Engineering Order: pages of the workspaces use them. A fresh UAT
  system starts with them, and the upgrade makes them again on a database
  where an earlier release removed them.
- **The mock pulls stay off.** v1.2.1 has four scheduled pulls that read a
  mock feed (PROMISE, PSS, PSOS and P-Circle). On a system without sample data
  they are off while their system is in mock mode, after `--init-db` and after
  the upgrade.
- **The upgrade holds the mail queue.** After the module upgrade, every mail
  that waits in the mail queue (state Outgoing) is held: the mail that the
  upgrade queued, and the mail that waited in the queue before the upgrade.
  Odoo sends none of it until you run `deploy-app.sh --release-queued-mail`,
  after the owner's review.
- **The fixes of Test Outcome 10.05** (new in v1.2.1): the 34 fixes of the
  round and two later ones (R14 and R16). Among them:
  - the red menus of 10.05, with Agent Profile, Manual PO and Customer Portal
    SMQR Tickets; Export Documentation is under Orders;
  - a campaign goes Draft > Submitted > Reviewed > Approved, and only an
    Approved campaign prices orders. A campaign price line takes a Package UOM
    and a Packaging Price. Confirm refuses a campaign line below the band of
    its price, and a priced campaign line whose Quantity per Package or
    Packaging Price changed, until Apply Campaign runs again;
  - Customer Packaging has no Customer account or Packaging type, and
    Customer Packaging Assignment > New assigns the ticked customers to one
    packaging. Save refuses a change of a packaging that a Submitted,
    Reviewed or Approved campaign uses;
  - each part has a Delivery Based On (PO / IDDI), PO until a user sets IDDI.
    At 17:00 each day, the open back order lines of PO parts go on one
    confirmed PO per supplier and warehouse;
  - a new order saves with only its Customer, its Delivery date starts at the
    Order date plus one day, 12:00, and its Customer picker offers only the
    customers that Save accepts. An Export Order needs its export contract
    for Confirm;
  - a new IDDI number starts with IDDI- and continues the DIO- counter. The
    IDDI header is above the tabs 01 Detail line, 02 Pallet breakdown and
    03 RPPC & TMS integration; + Add Pallet builds a pallet, and the QR labels
    of the pallets print;
  - a system administrator keys, saves and confirms a Manual PO. It e-mails
    its supplier and goes to EBS as poType MANUAL; Supplier Portal > Order
    lists it read-only;
  - ECC Generation puts only the ticked IDDIs on a PO, and ECCT rows show the
    PO line that Close & Bill makes;
  - Agent Profile takes the place of the AGT agent registry, and Supplier
    Profile lists no agents;
  - each workbench table has white column names on a #305496 header row.
- **The 17:00 back order PO run is on** (new in v1.2.1). The scheduled action
  `perodua_supplier_execution.cron_perodua_backorder_purchase_orders` comes on
  with the upgrade (`Cron jobs new with this release: ... (on)`). Its first
  run is at the first 17:00 Kuala Lumpur time after the module upgrade, or
  when v1.2.1 starts if that time has passed. That run also takes the back
  orders made before the upgrade. It puts each open back order line of a PO
  part on a PO, but not a line of a BTB order, and not a line that it gives
  a No PO Reason (campaign order, no supplier, Stop IDDI Creation window, no
  receipt operation). It confirms each PO at once (a PO that needs approval
  is not made, and its lines get a No PO Reason). It sends no mail and calls
  no EBS. #1357 gives each existing part Delivery Based On PO, so the first
  run takes the open back order lines of all parts. The new scheduled action
  `perodua_supplier_execution.cron_manual_po_supplier_email_sync` runs every
  15 minutes: it records whether the supplier e-mail of a Manual PO was sent
  or failed, and sends no mail.
- **POSTs from another site are refused** (new in v1.2.1). The POST routes
  of the workbench web page (`/uiux/api/...`) that take no CSRF token refuse
  a request whose `Origin` names another host (another name of the same site
  too), or whose `Sec-Fetch-Site` is not `same-origin` or `none` (403). All of
  them except the two file uploads also take only
  `Content-Type: application/json` (415). Sign-in and sign-out
  (`/uiux/api/session/login` and `logout`) check the origin in the same way
  (403). The hand-over callback (`/uiux/api/handover/callback`) is a POST
  from another host by design: the ticket page of the hub posts it to the
  module name. It checks its signed ticket (for this module name, in time,
  used once), and that the `Origin` is the hub and `Sec-Fetch-Site` is
  `same-site`. From v1.2.2 the hub posts a signed id_token there in place of
  the ticket, with the same checks (see
  [What v1.2.2 changes](#what-v122-changes)). The requests of the web page pass these checks. The nginx of
  the web image and `https.sh` pass the host name on, so the servers need no
  change. A front proxy must keep the `Host` header, as before.
- **How long the upgrade takes.** On the sandbox, with v1.2.0 (the same module
  upgrade from v1.0.8): about 2.5 minutes, with the App down for about 1.5
  minutes of it. The way back with `restore.txt` took about 1 minute. The
  steps that set `max_locks_per_transaction` 128 (stop the App, set the value,
  restart PostgreSQL, start the App) kept the App down for about 20 seconds.
  A larger database takes longer.

A fresh UAT system is set up as before, with `deploy-app.sh --init-db`.

## What v1.0.8 changes

v1.0.8 (revision `0a36b810`) changes one controller and the web page. No
module version changed: the Odoo modules are the same as in v1.0.4 to v1.0.7,
so `deploy-app.sh --upgrade` keeps the data and runs no module upgrade.

- **The launcher of stgiss looks as before v1.0.5.** Each module is a card
  with its icon, its name and its line of description, without the host name,
  in the order Perodua SPD, Customer Portal, Supplier Portal. A module that the
  user may not open shows "No permission".
- **The left rail lists every portal that the user may open,** on stgiss and
  on each module name. The current portal is marked. A click on another
  portal opens it on its own name, signed in through the hand-over.

## What v1.0.7 changes

v1.0.7 (revision `4cbd9791`) changes the web page only. The Odoo modules are
the same as in v1.0.4 to v1.0.6, so `deploy-app.sh --upgrade` keeps the data
and runs no module upgrade.

- **A module name opens its workspace directly.** After the sign-in
  hand-over, `stgissrp`, `stgisssp` and `stgisscp` open the first page of their
  workspace, not a "Workspaces" page with one card. When the user may not open
  that workspace, the "Workspaces" page stays and says so.
- **One launcher, on stgiss.** On a module name, the "Workspaces" button of
  the left rail goes to the launcher of `stgiss`, which lists the modules.

## What v1.0.6 changes

v1.0.6 (revision `32600679`) corrects one defect of v1.0.5 in the web page:
after the sign-in hand-over, every page of `stgissrp`, `stgisssp` and
`stgisscp` showed "Something went wrong" (the browser console showed
`TypeError: Illegal invocation`). The Odoo modules are the same as in v1.0.4
and v1.0.5, so `deploy-app.sh --upgrade` keeps the data and runs no module
upgrade. A server that runs v1.0.5 must move to v1.0.6.

## What v1.0.5 changes

v1.0.5 (revision `bd9848e4`) changes the sign-in and the web page. The Odoo
modules are the same as in v1.0.4: no module version changed, so
`deploy-app.sh --upgrade` keeps the data and runs no module upgrade.

- **Each host name shows only its own workspace:**

  | Host name | Shows |
  | --- | --- |
  | `stgissrp.perodua.com.my` | Perodua SPD (Resource Planning) |
  | `stgisssp.perodua.com.my` | Supplier Portal |
  | `stgisscp.perodua.com.my` | Customer Portal |
  | `stgiss.perodua.com.my` | The sign-in only, then links to the user's modules |
  | Any other name, such as `127.0.0.1` or `localhost` (SSH tunnel) | All three |

- **Sign in once:** a module name sends the user to stgiss to sign in, then
  back, signed in, with a one-time ticket. From v1.2.2 stgiss sends a signed
  id_token (OpenID Connect) in place of the ticket.
- **One sign-out ends every name.** A new password sign-in of the same user
  elsewhere also ends them: one sign-in per user, as before.
- **The hand-over needs `PUBLIC_BASE_URL` on the sign-in host:**
  `https://stgiss.perodua.com.my/dev` in the grey environment (`https://`, the
  sign-in host, no port other than 443). Otherwise each name keeps its own
  password sign-in, as in v1.0.4, and `deploy-app.sh` prints a warning.
- **The host table** is the Odoo system parameter
  `perodua_client_stable.hosts` (JSON). Change it in Odoo; no new release is
  necessary.

This `scripts` folder also adds `deploy-app.sh --upgrade`, and `https.sh apply`
now marks the session cookie `Secure`. See [Sign in once](#sign-in-once-v105).

## The demo-uiux line

`deploy-app.sh` deploys one of two lines. Each has its own block of pins at
the top of the script:

| | client-stable-uiux (the default) | demo-uiux |
| --- | --- | --- |
| Block | `RELEASE=`, `REVISION=`, `ODOO_IMAGE=`, `WEB_IMAGE=`, the module lists | `DEMO_RELEASE=`, `DEMO_REVISION=`, `DEMO_ODOO_IMAGE=`, `DEMO_WEB_IMAGE=`, the `DEMO_` module lists |
| Release in this kit version | v1.2.2 | `demo-uiux-grey-v0.56.1` (`--upgrade` with a module upgrade from `demo-uiux-grey-v0.55.0` and `demo-uiux-grey-v0.55.1`) |
| Workspaces | 4 (the client menu profile) | all 8 of the demo line |
| A new database (`--init-db`) | no business data | the demo seed: sample data, mock screens and personas |
| Accounts of a new database | `whadmin`, `admin1`, `admin2` / `perodua`; the business roles also `perodua` | `whadmin`, `admin1`, `admin2` / `perodua`; each other account a new random password, in `seeded-accounts.txt` (root only) |
| Portal accounts | refused | portal mode `off` until portal users sign in through the hub |
| 17:00 Job Order Inbound run | off | on in a new database (owner decision of 2026-11-07; w4d stays on the client-stable-uiux line); a module upgrade keeps the flag that it had, so grey needs step 9 below once |
| Mock intake pulls (PROMISE, PSS, PSOS, P-Circle) | off while in mock mode, after `--init-db` and after a module upgrade | on, as on the demo line; a module upgrade keeps the flag that each one had |
| Outgoing email | off until `SMTP_HOST` is set | the same (`PERODUA_MAIL=off` without `SMTP_HOST`), or `IMAGE_MAIL=on`: the test Gmail settings inside the Odoo image (below) |
| Default `PROJECT_NAME` and `DB_NAME` | `perodua-client-uiux`, `perodua` | `perodua-demo-uiux`, `perodua_demo` |

The line is chosen at the first deployment of a directory, with
`--line demo-uiux` or `PERODUA_LINE=demo-uiux` in its `app.env`. Every later
run, `--upgrade` too, keeps it: `app.env` and `.deployment-identity` name it.
A directory never changes its line. To move an environment to the other line,
deploy that line in a **new directory with a new empty database**, with
`--replace OLD_DIR` (below). The old directory, its database and its
attachments stay as they are.

### What demo-uiux-grey-v0.56.1 has

The grey release v0.56.1 is revision `eefe5d72` of the app master (4 November
2026, after app PR #2241). Its Odoo image
(`perodua-odoo:demo-uiux-grey-v0.56.1`) is the demo-uiux image of that
revision, with the test mail settings of the owner (below): the same mail
files, byte for byte, as in v0.55.1. Its web image
(`perodua-odoo:demo-uiux-grey-web-v0.56.1`) is the web image of v0.56.0, which
is v0.56.1 without the mail settings, as v0.55.0 was to v0.55.1.

It has all of v0.55.1:

- **The sign-in hub** in its own module, `perodua_sso_hub` (app PR #2202):
  stgiss is the OpenID Connect provider for the module names and for WOM and
  TMS, as on v1.2.2. The module keeps the Odoo system parameters
  `perodua_client_stable.*` (owner answer d05) and needs no
  `perodua_client_stable`.
- **W1 of the /my removal** (app PR #2224): the clean-up for the later waves
  (the /my routes of Odoo stay), no menu that opens an external URL, the new
  text of the IDDI and ECC PO release e-mails, and the `/web/health` probes.
- **The Outcome 10.26, 10.27 and 10.30 rounds** (app PRs #2122 and #2195).

And these, new (owner decision of 4 November 2026: grey gets them now):

- **The access door of app issue #1437** (app PR #2239): the server can check
  the role rights on every route. The door stays **off**: the system parameter
  `perodua.access.enforce` is not set, and no value or another value is off.
- **W2 of the /my removal** (app PR #2242): the engine for the external
  accounts. It stays dark: the hub lets a share account cross to a module
  name only while the system parameter `perodua_sso_hub.external_signin` is
  `on`, and it is not set. External accounts sign in with the password only
  (owner decision d28 C): the module upgrade clears the two-factor key and
  the trusted devices of each share account, and posts a note on its contact.
- **The WOM and TMS cards** in the Workspaces launcher (app PR #2241).
- **Fixes of the sign-in hub** (`perodua_sso_hub` 19.0.1.2.0).

Its Odoo modules are not those of v0.55.x: 11 `perodua_*` modules have a new
version, `perodua_portal` now depends on `perodua_external_access`, and
`perodua_uiux_api` on `auth_totp_mail` (both already installed on a database
of v0.55.x). Thus `--upgrade` from v0.55.0 or v0.55.1 runs a **module
upgrade** (`-u`). See [Upgrade the demo-uiux line](#upgrade-the-demo-uiux-line).

### Mail from the image (IMAGE_MAIL)

**Owner decision, 4 November 2026:** from `demo-uiux-grey-v0.55.1`, the grey
Odoo image carries the owner's test Gmail settings and the app password of
that Gmail account (`/etc/perodua/mail/demo-uiux.env` and
`demo-uiux.password`). It is only a test account. Anyone who can pull the
image, or has root on the grey App server, can read the password. To stop it,
revoke the app password in that Google account; the mail of the image then
fails to sign in, and nothing else changes.

The `app.env` of the demo-uiux directory chooses the mail:

| `app.env` | Outgoing email |
| --- | --- |
| no `IMAGE_MAIL`, no `SMTP_HOST` | off (`PERODUA_MAIL=off`), as before |
| `IMAGE_MAIL=on`, `MAIL_REDIRECT_TO=you@example.com` | the settings of the image, every email to that one test address |
| `IMAGE_MAIL=on`, `MAIL_REDIRECT_TO=off` | the settings of the image, **every email to its real recipients** |
| `SMTP_HOST` and the other `SMTP_` settings | the settings of `app.env`, as on the client line |

- `IMAGE_MAIL=on` needs `MAIL_REDIRECT_TO`. It refuses the `SMTP_` settings
  (one mail source), `--mail`, and the client-stable-uiux line.
- The value of `MAIL_REDIRECT_TO` in `app.env` takes the place of the test
  address that the image file names.
- `--check-config` checks these settings. `sudo bash deploy-app.sh
  --send-test-mail ADDRESS --dir /opt/perodua-app-demo` sends one test email
  with them.
- At its first start with mail on, Odoo holds the mail that waited in the
  queue: review it in Settings > Technical > Emails, then Retry or Cancel it.

Grey runs v0.55.1 with these two lines in `/opt/perodua-app-demo/app.env`.
They stay through the `--upgrade` to v0.56.1, in the new `app.env` and in the
`app.env` of the backup: the scripts folder of v0.55.1 knows them.

A directory of v0.55.0, for the real recipients, in this order:

1. `sudo bash deploy-app.sh --upgrade --dir /opt/perodua-app-demo` from
   v0.55.0, without the two lines below. Wait for `Deployment verified:
   demo-uiux-grey-v0.56.1`.
2. Add these two lines to `/opt/perodua-app-demo/app.env`:

   ```
   IMAGE_MAIL=on
   MAIL_REDIRECT_TO=off
   ```

3. `sudo bash deploy-app.sh --dir /opt/perodua-app-demo` (no `--upgrade`).

The scripts folder of v0.55.0 refuses these two lines (`Unknown
configuration key: IMAGE_MAIL`), and the way back of `restore.txt` runs it.
So add them only after a verified `--upgrade`. If they are in `app.env`
during an `--upgrade` from v0.55.0, its backup saves `app.env` without them,
so that the way back still works with the mail off.

A kit version without a pin of this line (its block holds placeholders)
stops every run with `--line demo-uiux` before it changes anything:
`This scripts folder pins no release of the demo-uiux line yet`.

### Switch the grey environment to the demo-uiux line

The grey environment keeps `/dev/`, port 8110, the four host names
(`stgiss`, `stgissrp`, `stgisssp`, `stgisscp.perodua.com.my`), the certificate
and the issuer `https://stgiss.perodua.com.my/dev`. The HTTPS front and its
routes file need no change. Only the names change: the old directory, project
and database stay as they are, so the new deployment needs a new directory, a
new project and a new database. The defaults of the line are those new names,
`PROJECT_NAME=perodua-demo-uiux` and `DB_NAME=perodua_demo`. Each step on grey
needs the owner's yes. The full steps are in
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#switch-an-environment-to-the-demo-uiux-line):

1. On the DB server: a new empty database, such as `perodua_demo`, with
   `deploy-db.sh` (`DB_MODE=empty`, `DB_NAME=perodua_demo`, the same
   `DB_USER`). The database of the client line stays.
2. On the App server, a new directory with its `app.env`: the line, the new
   database and project, and the settings of the page as in
   `/opt/perodua-app/app.env` (`HTTP_PORT`, `BIND_IP`, `PUBLIC_ROOT`,
   `ENVIRONMENT_LABEL`, `PUBLIC_BASE_URL`), such as:

   ```
   PERODUA_LINE=demo-uiux
   DB_HOST=<the DB server>
   DB_NAME=perodua_demo
   PROJECT_NAME=perodua-demo-uiux
   HTTP_PORT=8110
   BIND_IP=127.0.0.1
   PUBLIC_ROOT=/dev
   ENVIRONMENT_LABEL=DEV environment
   PUBLIC_BASE_URL=https://stgiss.perodua.com.my/dev
   ```

3. Deploy it in the place of the client line:

   ```bash
   sudo bash deploy-app.sh --dir /opt/perodua-app-demo --init-db --replace /opt/perodua-app
   ```

   The new database gets its modules and its demo seed while the client line
   still runs. Right before the new App starts, the App of `/opt/perodua-app`
   stops; it is not removed. If the new App then fails its checks, the run
   stops it and starts the old one again.
4. `/opt/perodua-app-demo/rollback.sh` is the way back: it stops the
   demo-uiux App and starts the client-stable-uiux App again, each with its
   own data. `sudo cat /opt/perodua-app-demo/seeded-accounts.txt` lists the
   passwords of the seeded accounts.

### Upgrade the demo-uiux line

`sudo bash deploy-app.sh --upgrade --dir /opt/perodua-app-demo` from the
`scripts` folder of a newer kit version moves the directory to the grey
release that it pins, as for the client line. A module upgrade (`-u`) runs
only from a module fingerprint and a release that its demo-uiux block accepts
(`DEMO_MODULE_UPGRADE_FROM`, `DEMO_OLD_RELEASES_ACCEPTED`: lists). This kit
version accepts the fingerprint `f439f02d565f7782f8f3d9461ca3cb70` (the Odoo
modules of v0.55.0 and of v0.55.1), in a directory of
`demo-uiux-grey-v0.55.0` or `demo-uiux-grey-v0.55.1`. v0.56.1 has other
modules (fingerprint `64c105d49204847ccc054fc50c1c28a5`), so its `--upgrade`
runs a module upgrade, as the move of the client line to v1.2.2 does
([Module upgrade](#module-upgrade--u)): the checks, the confirmation, the
backup, the mark, one run of `-u`, the check of the result and the held
mail. A directory of another release, or a database with another
fingerprint, is refused before the App stops.

- **The modules of `-u`.** The installed `perodua_*` modules. On a database
  that `--init-db` of v0.55.0 set up, they are the 34 `perodua_*` modules
  that `DEMO_INIT_MODULES` installs with its dependencies: all those of the
  image but `perodua_client_stable` and `perodua_reporting`. The new
  dependencies are installed already: `perodua_external_access` through
  `perodua_agent_portal`, and the Odoo module `auth_totp_mail`, which Odoo
  installs by itself with `auth_totp` and `mail` (`auto_install`). If one is
  not installed, Odoo installs it in the same `-u`.
- **What `-u` changes.** One migration script runs: `perodua_uiux_api`
  19.0.1.557.0 clears the two-factor key and the trusted devices of each
  external (share) account that has them, with SQL, so Odoo sends no security
  email. It posts an internal note on the contact of each such account.
- **The mail.** With `IMAGE_MAIL=on`, the run of `-u` has the mail settings of
  the image. The mail that it queues, and the mail that waited in the queue,
  is held (Settings > Technical > Emails, status Delivery Failed) until
  `--release-queued-mail`. List it with the command of
  step 13 of [Upgrade an App server to v1.2.2](#upgrade-an-app-server-to-v122),
  with the database name of this directory (`-d perodua_demo`), and release it
  with `sudo bash deploy-app.sh --release-queued-mail --dir /opt/perodua-app-demo`.
- **The seeded accounts.** After the check of `-u`, each account that still
  has the seed password `perodua` gets a new random password, added to
  `seeded-accounts.txt`, except `whadmin`, `admin1` and `admin2`. This
  includes an account that someone gave the password `perodua` by hand. On
  grey, the known ones are the SSO test accounts `womtest1` and `tmstest1`. By the
  owner's decision of 4 November 2026 they keep `perodua`, so step 8 below
  gives it to them again. Odoo 19
  sends the email "Security Update: Password Changed" at once to each such
  account that has an email address: with `MAIL_REDIRECT_TO=off`, to that
  address. This email is not held. A run that stops after the database has
  those passwords keeps them in `seeded-accounts.pending` (root only); the
  next run lists them.
- **The cron flags** go back as before the upgrade, the mock intake pulls too.
  The 17:00 Job Order Inbound run of grey is off (`--init-db` of kit PR #40
  switched it off), so it stays off until step 9 below.
- **The lock table of the way back.** A demo database has more objects than a
  database of the client line: a local database of the demo-uiux image
  v0.52.0, with 162 modules, needs 12,778 locks with the margin, and a DB server with
  `max_locks_per_transaction` 128 and `max_connections` 100 has room for
  12,800. When the count is more than the room, `--upgrade` stops before the
  App stops and prints the steps that give the DB server the room (as in
  "Before you start" of [Upgrade an App server to v1.2.2](#upgrade-an-app-server-to-v122)).
  These steps restart PostgreSQL. Step 3 below shows the count before the
  time when nobody works, so that you can plan them.
- **The way back** is `restore.txt` in the backup folder, all of its steps,
  as after the module upgrade of the client line. Its step 5 runs
  `deploy-app.sh` from a `scripts` folder of the old release: keep it. With
  git, make that folder before you change the clone, for example
  `git worktree add --detach ../perodua-kit-v0.55.1 fec880e` (kit commit
  `fec880e` and `7af6a40` pin v0.55.1, and `f7f7486` pins v0.55.0).

On grey (v0.55.1, with `IMAGE_MAIL=on` and `MAIL_REDIRECT_TO=off`), in a
`tmux` session, from the `scripts` folder of this kit version:

1. `grep -E '^DEMO_(RELEASE|REVISION)=' deploy-app.sh` shows
   `DEMO_RELEASE=demo-uiux-grey-v0.56.1` and
   `DEMO_REVISION=eefe5d72492b0cbfd81564b1dd6fd72faed394ee`.
2. `sudo bash deploy-app.sh --check-config --dir /opt/perodua-app-demo` shows
   `Configuration valid for demo-uiux-grey-v0.56.1. Nothing was changed.`
3. Before the time when nobody works, count the locks. Run the command of
   step 4. It changes nothing, and the App keeps running. It pulls the
   images, then shows
   `Locks for the way back: ... With a margin of 1000 it can need M. The DB server has room for R: ...`.
   At the question, press Enter without the name. It then shows
   `Nothing was changed: /opt/perodua-app-demo still runs demo-uiux-grey-v0.55.1.`
   - When R is M or more, the DB server needs no step.
   - When the run stops with
     `Database preflight: module upgrade refused: the way back can fail`, it
     prints 5 steps. They stop the App, set `max_locks_per_transaction` on the
     DB server (192.168.23.12) and restart PostgreSQL. Get the owner's yes,
     and do them at the start of the time when nobody works, before step 4.
4. `sudo bash deploy-app.sh --upgrade --dir /opt/perodua-app-demo`. The first
   part changes nothing, and the App keeps running. It shows
   `Database perodua_demo has the modules of demo-uiux-grey-v0.55.1 (fingerprint f439f02d565f7782f8f3d9461ca3cb70). demo-uiux-grey-v0.56.1 has other modules: this upgrade runs a module upgrade (-u) of 34 modules. N attachments.`,
   the lock line, `Retired data: none.`, the guard
   (`UAT guard: accepted: ... none is perodua_client_stable and none relies on it`)
   and the plan, then asks `Type perodua_demo to start the module upgrade:`.
5. Type `perodua_demo`. From here the App is down until the end. It ends with
   `Deployment verified: demo-uiux-grey-v0.56.1 (eefe5d72492b0cbfd81564b1dd6fd72faed394ee)`,
   the backup folder (`/opt/perodua-app-demo/backups/TIME-demo-uiux-grey-v0.55.1`),
   the line `Held mail: N ..., M ...` and
   `Outgoing email: the mail settings inside the Odoo image (IMAGE_MAIL=on), every email to its real recipients.`
6. Review the held mail with the owner, then release it (above).
7. `sudo cat /opt/perodua-app-demo/seeded-accounts.txt`: the lines after
   `# TIME, module upgrade to demo-uiux-grey-v0.56.1:` name the accounts that
   got a new password. When there is no such line, no account changed.
8. The SSO test accounts `womtest1` and `tmstest1` keep the password
   `perodua` (owner decision, 4 November 2026; the SSO guide for Asolute
   gives it). When step 7 names them, give them `perodua` again.
   On the App server, run Odoo's shell as `deploy-app.sh` does:

   ```bash
   sudo docker compose --project-name perodua-demo-uiux --file /opt/perodua-app-demo/compose.yml run --rm --no-deps -T odoo \
     bash -c 'PGPASSWORD="$DB_PASSWORD" exec odoo shell -c /etc/odoo/odoo.conf -d "$DB_NAME" --db_host="$DB_HOST" --db_port="$DB_PORT" --db_user="$DB_USER"' <<'EOF'
   users = env['res.users'].with_context(active_test=False).search([('login', 'in', ['womtest1', 'tmstest1'])])
   users.write({'password': 'perodua'})
   env.cr.commit()
   print('perodua again:', ' '.join(sorted(users.mapped('login'))))
   EOF
   ```

   It shows `perodua again: tmstest1 womtest1`. The two accounts have no
   email address, so Odoo sends them no "Security Update" email. Each later
   module upgrade gives them a new password again: do this step after each.
9. Switch the 17:00 Job Order Inbound run on, one time (owner decision of
   7 November 2026, which reverses w4d on the demo-uiux line). Run Odoo's
   shell as in step 8:

   ```bash
   sudo docker compose --project-name perodua-demo-uiux --file /opt/perodua-app-demo/compose.yml run --rm --no-deps -T odoo \
     bash -c 'PGPASSWORD="$DB_PASSWORD" exec odoo shell -c /etc/odoo/odoo.conf -d "$DB_NAME" --db_host="$DB_HOST" --db_port="$DB_PORT" --db_user="$DB_USER"' <<'EOF'
   job = env.ref('perodua_supplier_execution.cron_perodua_inbound_job_orders')
   job.write({'active': True})
   env.cr.commit()
   print('17:00 Job Order Inbound run active:', job.active)
   EOF
   ```

   It shows `17:00 Job Order Inbound run active: True`. Each later module
   upgrade keeps it on: this step is needed only once.
10. Give the cron thread 900 seconds, one time (owner decision of
    8 November 2026, [The Odoo command](docs/DEPLOYMENT.md#the-odoo-command)).
    A `deploy-app.sh` run of this kit version writes
    `"--limit-time-real-cron=900"` into the Odoo command of `compose.yml` only
    in a directory on a release that this kit pins (`client-stable-uiux-v1.2.2`
    or `demo-uiux-grey-v0.56.1`). A grey directory on another release (for
    example a release rolled by hand, such as
    `demo-uiux-grey-v0.58.1-oracle2`) keeps its old command: without this step,
    a cron pass that runs longer than 120 seconds (the 17:00 Back Order POs
    run) reloads the whole Odoo server. Do this step at a time when no cron
    runs (not near 17:00). The App restarts, so it is down for about a minute.

    ```bash
    sudo grep -n -- '"--workers=0"' /opt/perodua-app-demo/compose.yml
    ```

    It shows one line, the `command:` of the `odoo` service. When the line
    has `"--limit-time-real-cron=900"` already, stop here: nothing is needed.
    Otherwise, keep a copy and add the option:

    ```bash
    sudo cp -p /opt/perodua-app-demo/compose.yml /opt/perodua-app-demo/compose.yml.before-cron-limit
    sudo sed -i 's/"--workers=0"\]$/"--workers=0", "--limit-time-real-cron=900"]/' /opt/perodua-app-demo/compose.yml
    sudo grep -c -- '"--workers=0", "--limit-time-real-cron=900"]' /opt/perodua-app-demo/compose.yml
    ```

    The last command shows `1`. Then recreate the Odoo container and check
    the command that it runs:

    ```bash
    sudo docker compose --project-name perodua-demo-uiux --file /opt/perodua-app-demo/compose.yml up -d --force-recreate odoo
    sudo docker inspect --format '{{json .Config.Cmd}}' \
      "$(sudo docker compose --project-name perodua-demo-uiux --file /opt/perodua-app-demo/compose.yml ps -q odoo)"
    ```

    The last command shows the list of the command with
    `"--limit-time-real-cron=900"` at its end, and
    `sudo docker compose --project-name perodua-demo-uiux --file /opt/perodua-app-demo/compose.yml ps odoo`
    shows `(healthy)` after the start. The way back: copy
    `compose.yml.before-cron-limit` back to `compose.yml` and run the same
    `up -d --force-recreate odoo`. A later `deploy-app.sh` run of a kit
    version that pins the grey release writes the option itself. A roll by
    hand that writes a new `compose.yml` must keep the option, or do this
    step again.

## Repository layout

| Path | Contents |
| --- | --- |
| `scripts/` | `install-dependencies.sh`, `deploy-db.sh`, `deploy-app.sh`, `service.sh`, `uninstall.sh`, the helpers they use (`uat_guard.py`, `uat_admins.py`, `uat_demo.py`, `reset_database.py`), `iss-api.sh` (ISS-Oracle API), `rp-adapter.sh` (RP adapter), `oracle-view.sh` (Oracle Field Browser), `rp-service.sh` with `rp-service/` (RP service), `rp-cut.sh` with `rp-cut/` (gives one domain of Odoo to the RP service, or brings it back: [docs/rp-cut.md](docs/rp-cut.md)), `rp-image.sh` (on the Mac: builds and pushes the images of the RP service), `https.sh` with `nginx-snippets/` (HTTPS with nginx, the certificate from an issuer or Let's Encrypt), `stream-image.sh` (on the Mac: puts pinned images on a server, see [Install from streamed images](#install-from-streamed-images)), `client-check.ps1` (the check of each host name from a Windows PC) and the configuration templates. Your `deploy.conf`, backups and filestore archive also go here. |
| `docs/` | [DEPLOYMENT.md](docs/DEPLOYMENT.md) (full reference), [RUNBOOK.md](docs/RUNBOOK.md) (self-check after deployment), [rp-service.md](docs/rp-service.md) (the RP service) and [WAF-REDIRECT-LOOP-2026-10-08.md](docs/WAF-REDIRECT-LOOP-2026-10-08.md) (record of a redirect loop behind a WAF) |
| `tests/` | Automated checks, see [tests/README.md](tests/README.md) |

## 1. Download (both servers)

```bash
curl -fL https://api.github.com/repos/jhchong0405/perodua-server-dependencies/tarball/main -o setup.tar.gz
mkdir -p setup && tar -xzf setup.tar.gz -C setup --strip-components=1 && cd setup/scripts
```

Or, with git: `git clone https://github.com/jhchong0405/perodua-server-dependencies.git`,
then `cd perodua-server-dependencies/scripts`; update later with `git pull`. Use one
of the two, not both in the same place.

**All commands below run in this `scripts` folder.**

Standard Ubuntu servers include `curl`. On a minimal image without it, first run
`sudo apt-get update && sudo apt-get install -y curl ca-certificates`.

## 2. DB server

```bash
sudo bash install-dependencies.sh --role db
sudo bash deploy-db.sh
```

On one server, run `sudo bash install-dependencies.sh --role app` as well before
`deploy-db.sh`: the App runs in Docker, and the database setup needs Docker there.

The script asks:

1. What to set up: press Enter for a fresh UAT system.
2. Where the App runs: press Enter for another server, or enter 2 if it runs on
   this server too. With 2, questions 3 and 4 are skipped: PostgreSQL listens
   only on Docker's address on this server, accepts only the App's containers,
   and starts after Docker when the server boots.
3. This server's internal IP: it lists the addresses it found; press Enter to use
   the suggested one.
4. The App server's IP, as this server sees it: its private IP if both servers
   share a private network, otherwise its public IP (`curl -4 -s ifconfig.me`
   on the App server shows it). If you enter this server's own address, the
   script offers the one-server setup instead.
5. A new database password (at least 12 characters), twice. Keep it for the App server.

If an answer cannot be used, the script says why and asks again. Wait for
`SUCCESS`; it ends by printing the `DB_HOST` for the App server. A fresh UAT
system needs no backup settings. The answers are saved in `scripts/deploy.conf`
and reused by later runs.

`deploy-db.sh` also sets `max_locks_per_transaction` to 128 in
`postgresql.conf` when it is lower (a higher value stays), and restarts
PostgreSQL for it: the way back of an upgrade restores the database in one
transaction, which needs this room (see
[The lock table of the way back](docs/DEPLOYMENT.md#the-lock-table-of-the-way-back)).
A later run changes nothing. On a DB server whose App already runs, a run that
raises the value closes the App's connections for a moment: stop the App
first.

## 3. App server

```bash
sudo bash install-dependencies.sh --role app
sudo systemctl enable --now docker
sudo bash deploy-app.sh --init-db
```

Enter the DB server's IP (the `DB_HOST` printed by `deploy-db.sh`). On one
server the database settings are already filled in; press Enter. Press Enter to
keep the defaults for the database port, name and user and the web port (8110).

Then choose who may open the web page:

- **Only this server**: open it from your computer through the SSH tunnel that
  the script prints at the end.
- **The private network**, through the server's private address (the default
  when the server has one).
- **Every computer that can reach the server.** On a server with a public IP,
  anyone on the internet could then sign in with the UAT passwords below. Put a
  firewall in front of the web port first: your cloud provider's firewall
  (security group), because ufw does not filter ports that Docker publishes. The
  script asks you to confirm this choice.

From v1.2.2, it then asks `Configure outgoing email now? [y/N]`:
[Outgoing email](#outgoing-email-v122-or-later) explains the questions. v1.2.1
does not ask.

Then enter the database password. When asked, enter the registry username and
password for `perodua-deploy.novutal.com`. The first run takes several minutes.

**Serving the page under a path, such as `/dev`:** before the first run, write
only those settings into `/opt/perodua-app/app.env`, one per line, without
quotes. The script asks for the database settings as above and adds them to the
file. [Two environments on one server](#two-environments-on-one-server) explains
the settings. `PUBLIC_BASE_URL` names the sign-in host `stgiss`: from v1.0.5 the
other host names hand their sign-in over to it ([Sign in once](#sign-in-once-v105)).

```
HTTP_PORT=8110
BIND_IP=127.0.0.1
PUBLIC_ROOT=/dev
ENVIRONMENT_LABEL=DEV environment
PUBLIC_BASE_URL=https://stgiss.perodua.com.my/dev
```

**If the first run stops at the database check** (a wrong `DB_HOST`, the DB
server's firewall, or a DB server that does not accept this App server), nothing
has used the database yet. The script prints this server's addresses. Correct
the setting in `/opt/perodua-app/app.env` or on the DB server and run
`sudo bash deploy-app.sh --init-db` again: it asks for the database password
again (press Enter to keep the one entered before).

## 4. Sign in and check

Open `http://APP_SERVER_IP:8110/app/` (or the web port you chose). If only this
server may open the page, open the SSH tunnel that `deploy-app.sh` printed and
use `http://localhost:8110/app/`.

| Login | Password | Access |
| --- | --- | --- |
| `whadmin`, `admin1`, `admin2` | `perodua` | Administrator |
| `planner`, `whouse`, `sop`, `op`, `finance` | `perodua` | Business role |

These accounts are for UAT only. Do not use this setup for production or expose it
to the internet. The database starts without business data: no parts, customers,
suppliers, orders or EBS/PROMISE register rows, and no customer types, holiday
types, order cycles, payment terms or price lists. From v1.2.0 the only order
types are Export Order and IHC / Engineering Order; MYR is the only currency.
Only the company (Perodua Parts Sdn Bhd) and the HQ warehouse are
set up ([check it without the web page](#check-the-data-without-the-web-page)).
Administrators add the lists with **+ New**; see
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#initialize-a-fresh-uat-system-on-the-app-server)
for the two codes campaigns need and how order types behave.

```bash
sudo docker compose -p perodua-client-uiux -f /opt/perodua-app/compose.yml ps
```

`web` and `odoo` should both be `healthy`. Running `deploy-app.sh` again keeps the
database and passwords and does not reinstall or upgrade modules. If the first run
stops part-way, see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#initialize-a-fresh-uat-system-on-the-app-server).
To move to a newer release and keep the data, see
[Upgrade to a new release](#upgrade-to-a-new-release).

## From a backup

You need a `database.dump` (`pg_dump -Fc`) with its SHA-256 and original locales,
and the matching `filestore.tar.gz` (`filestore/DB_NAME/...`). Use the same
database name on both servers.

- **DB server:** copy `database.dump` into the `scripts` folder and `chmod 600` it. Before
  running `deploy-db.sh`, run `cp deploy.conf.example deploy.conf && chmod 600 deploy.conf`
  and edit it: keep `DB_MODE=restore`, set `BACKUP_FILE`, `BACKUP_SHA256`,
  `DB_LC_COLLATE`, `DB_LC_CTYPE`, `DB_LISTEN_IP` (this server's internal IP) and
  `APP_CIDR` (the App server's `IP/32`). With a `deploy.conf` present the script
  asks no setup questions. For `en_US.utf8` locales, first run
  `sudo localedef -i en_US -f UTF-8 en_US.utf8`.
- **App server:** copy `filestore.tar.gz` into the `scripts` folder, `chmod 600` it and run
  `sudo bash deploy-app.sh` without `--init-db`. Only if it stops at
  `Filestore incomplete`, restore the archive and run it again:

```bash
sudo docker compose -p perodua-client-uiux -f /opt/perodua-app/compose.yml \
  run --rm --no-deps --user 0 --entrypoint bash \
  -v "$PWD/filestore.tar.gz:/restore.tar.gz:ro" odoo -ec \
  'test ! -d "/var/lib/odoo/filestore/$DB_NAME"; tar --no-same-owner -xzf /restore.tar.gz -C /var/lib/odoo; chown -R odoo:odoo "/var/lib/odoo/filestore/$DB_NAME"'
sudo bash deploy-app.sh
```

Sign in with the web login from the backup.

## Run the kit without a person (agents)

An agent, or another run that no person watches, gives each answer as an
option or a setting. Then no kit script waits for a question.

Set one of these two in each run:

- `KIT_NON_INTERACTIVE=1` in the environment. `sudo` removes the environment:
  put the variable after `sudo env`, as in
  `sudo env KIT_NON_INTERACTIVE=1 bash uninstall.sh --role app --confirm perodua-client-uiux`.
- `--non-interactive` on the command line of the script.

With either one, a script never reads the terminal: not stdin and not
`/dev/tty`, also when `ssh -t` gives it a pseudo-terminal. If no option or
setting gives an answer, the run stops, and the error names the option. Most
of these stops come before the run changes anything. These come later, after
steps that a rerun uses again; the deployment, its database and its data stay
as they were:

- A registry login (`deploy-app.sh`, `iss-api.sh`, `rp-adapter.sh`, and
  `oracle-view.sh install` without `--no-pull`): at the pull. The deployment
  directory is made by then, and for `iss-api.sh`, `rp-adapter.sh` and
  `oracle-view.sh` also its identity file.
- `deploy-db.sh` with `DOWNLOAD_USER` and no `--cloud-password-file`, for a
  database that is not deployed yet: after PostgreSQL is started and the state
  directory of the deployment is made. For a deployed database the file is not
  needed: nothing is downloaded again.
- `deploy-app.sh --upgrade` without `--confirm` for a module upgrade: after
  the pull of the new release and its checks. The App runs the old release.
- `deploy-app.sh --init-db` with an attachments volume that an earlier
  deployment left: after the checks of the database, before the volume or the
  database changes.

A script that starts another kit script passes the mode on: `service.sh reset`
runs `deploy-app.sh --non-interactive` with `KIT_NON_INTERACTIVE=1`.
`KIT_NON_INTERACTIVE` is `1` (never ask) or `0` or empty (ask on a terminal);
another value stops the run at once.

Without them, a script asks only when its stdin is a terminal. A script cannot
tell the `ssh -t` session of a person from the session of an agent: both are
pseudo-terminals. Thus an agent always sets the variable or the option.

| Script | Question | Option or setting that answers it |
| --- | --- | --- |
| `deploy-db.sh` | Guided setup without `deploy.conf`: what to set up, where the App runs, this server's internal IP, a public IP, the App server's IP, save | `--app-ip ADDRESS[/PREFIX] --listen-ip ADDRESS` (the App on another server; `--allow-public-listen` accepts a public `--listen-ip`) or `--app-here` (the App on this server). They always set up a fresh UAT system (`DB_MODE=empty`) and save `deploy.conf`. A rerun with the same options uses the `deploy.conf` that they saved; another `deploy.conf` stops the run. For a restore, write `deploy.conf` (`deploy.conf.example`) |
| `deploy-db.sh` | Database password | `--password-file FILE` (root-owned, `chmod 600`) |
| `deploy-db.sh` | Cloud download password of `DOWNLOAD_USER` | `--cloud-password-file FILE` (root-owned, `chmod 600`). curl gets it on its stdin and never asks |
| `service.sh` | `reset`: type the database name | `--confirm DATABASE` |
| `service.sh` | `reset`: registry login (an image of the line that is missing) | `KIT_NO_PULL=1` with the images streamed from the Mac ([Install from streamed images](#install-from-streamed-images)): the reset then also checks them before it deletes anything, and never asks |
| `uninstall.sh` | Type the database or project name | `--confirm NAME` |
| `uninstall.sh` | `--role db --purge`: type PURGE | `--confirm-purge PURGE` |
| `uninstall.sh` | Other containers with "perodua": delete them? | `--delete-old-containers PROJECT`, once for each Compose project. For the containers without one, `--delete-old-containers -:ID,ID` with the IDs that a run without the option lists (a plain `-` is refused: a container that starts later, such as the cron run of `rp-adapter.sh export`, must never match). A project or a container that it does not name stays. A run of `rp-adapter.sh` (label `com.perodua.rp-adapter`) is never listed |
| `uninstall.sh` | Also delete their volumes? | `--delete-old-volumes`. Without it the volumes stay |
| `deploy-app.sh` | Database settings, web port, who may open the page, outgoing email | `--config FILE` or `app.env` (`DB_HOST`, `BIND_IP`, the `SMTP_` settings, `MAIL_REDIRECT_TO`). `--mail` asks, and stops at once |
| `deploy-app.sh` | Database password, SMTP password | `DB_PASSWORD_FILE`, `SMTP_PASSWORD_FILE`, or the saved secrets of an earlier run |
| `deploy-app.sh` | Registry login | `--no-pull` (or `KIT_NO_PULL=1`) with the images streamed from the Mac ([Install from streamed images](#install-from-streamed-images)), or `docker login perodua-deploy.novutal.com` on the server first |
| `deploy-app.sh` | `--upgrade` with a module upgrade: type the database name | `--confirm DATABASE` |
| `deploy-app.sh` | `--init-db`: delete the attachments volume that an earlier deployment of the project left files in | `--delete-old-attachments PROJECT_NAME_filestore`. Without it, the run stops before the volume or the database changes |
| `iss-api.sh` | First install: the settings and the database password | `--config FILE` with `DB_PASSWORD_FILE`, or the saved `iss-api.env` |
| `iss-api.sh` | Registry login | `install --no-pull` (or `KIT_NO_PULL=1`) with the image streamed from the Mac ([Install from streamed images](#install-from-streamed-images)), or `docker login` first |
| `iss-api.sh` | `uninstall`: type the project name | `--confirm PROJECT` |
| `iss-api.sh` | `check --key`: the API key | `check --key-file FILE` (the key on the first line) |
| `rp-adapter.sh` | First install: the settings and the secrets | `--config FILE` with `DB_PASSWORD_FILE` (and `API_KEY_FILE` with `API_URL`), or the saved `rp-adapter.env` |
| `rp-adapter.sh` | Registry login | `install --no-pull` (or `KIT_NO_PULL=1`, which also covers `health`, `survey`, `export`, `api-health` and `run`) with the image streamed from the Mac ([Install from streamed images](#install-from-streamed-images)), or `docker login` first |
| `rp-adapter.sh` | `uninstall`: type the directory | `--confirm DIR` |
| `https.sh` | `csr --key` with an encrypted key: its pass phrase | `--key-pass-file FILE` (the pass phrase on the first line). openssl never asks |
| `https.sh` | `uninstall`: type yes | `--confirm yes` |
| `install-dependencies.sh` | None | apt-get runs with `-y`, `DEBIAN_FRONTEND=noninteractive`, and keeps a changed configuration file (`--force-confdef --force-confold`) |
| `oracle-view.sh` | `install`: registry login | `--no-pull` after a stream from the Mac, or `docker login` first |
| `oracle-view.sh` | `uninstall`: type the project name | `--confirm oracle-view` |
| `oracle-view.sh` | `drop-role`: type the role name | `--confirm oracle_view_rp` (and `--drop-staging` when `ovb_stage` holds tables) |
| `rp-service.sh` | None: it never asks | `uninstall` needs `--confirm perodua-rp`, or `--confirm perodua-rp-uat` for the second service. A pull uses the saved Docker login of root; without it the pull fails. `KIT_NO_PULL=1` uses only images that are on the server |

`oracle-view-stream.sh` runs on the Mac and asks nothing: ssh runs in batch
mode and sudo with `-n`. It has no `--non-interactive`. `rp-image.sh` also runs
on the Mac, asks nothing and has no `--non-interactive`.

`iss-api.sh logs --follow` asks nothing, but it runs until it is stopped: a
non-interactive run refuses it. An agent uses `logs` without `--follow`.

A secret file of an option (`deploy-db.sh --password-file` and
`--cloud-password-file`, `https.sh --key-pass-file`, `iss-api.sh check
--key-file`) must be a root-owned regular file, not a symlink, with no group or
other permissions (`chmod 600`). The scripts check it before any change. A file
saved on Windows (a carriage return at the end of the line) works for
`--key-pass-file` and `--key-file`; `--cloud-password-file` refuses it.

A server that must not log in to the registry gets its images from the Mac:
see [Install from streamed images](#install-from-streamed-images). `--no-pull`
(or `KIT_NO_PULL=1`) also makes the run non-interactive.

For example, a fresh UAT system on two servers:

```bash
# DB server (10.0.0.10), for the App server 10.0.0.20:
sudo env KIT_NON_INTERACTIVE=1 bash deploy-db.sh --app-ip 10.0.0.20 --listen-ip 10.0.0.10 \
  --password-file /root/db.password
# App server: app.env holds DB_HOST=10.0.0.10, BIND_IP and DB_PASSWORD_FILE=/root/db.password
sudo env KIT_NON_INTERACTIVE=1 bash deploy-app.sh --config /root/app.env --init-db
```

## Install from streamed images

Use this when a server must not log in to the registry. On grey, nobody types
the registry password on a server (owner rule of 2026-11-10). The Mac has the
registry login: it streams each pinned image to the server over ssh, and the
kit scripts use those images with `--no-pull`. With `--no-pull`, a script never
pulls, never logs in to the registry and never asks a question: it is also
`--non-interactive`. The settings, Compose and the checks are the same as
without it.

| Script | `--no-pull` belongs to | The pinned images it checks |
| --- | --- | --- |
| `deploy-app.sh` | a deployment, also `--init-db`, `--upgrade` and `--replace` | the Odoo image and the web image of the line (`client-stable-uiux` or `demo-uiux`) |
| `iss-api.sh` | `install` | `IMAGE` |
| `rp-adapter.sh` | `install` | `IMAGE` |
| `oracle-view.sh` | `install` | `IMAGE` (see [Install from a streamed image](#install-from-a-streamed-image)) |

`KIT_NO_PULL=1` in the environment does the same as `--no-pull` (`0` or no
value: the pull as before; another value stops the run at once). `sudo`
removes the environment: put the variable after `sudo env`, as in
`sudo env KIT_NO_PULL=1 bash iss-api.sh install --non-interactive`.
`oracle-view.sh` reads `KIT_NO_PULL` too, and also its own `OVB_NO_PULL`: when
both have a value, the values must be the same (else a usage error).

Owner rule C1: while the grey App runs on an Oracle DB, nobody runs
`deploy-app.sh`, `service.sh`, `rollback.sh`, `restore.txt` or
`grey-oracle-sync-wayback.sh` there (see [Install from a streamed
image](#install-from-a-streamed-image)). So the `deploy-app.sh` examples below
name another App server, `app-server`, and the next step that the helper prints
for `deploy-app.sh` says that it is not for the grey App while the rule holds.

1. On the Mac, in this repository, with Docker Desktop on the containerd image
   store, an ssh key that logs in to the server without a question, and
   `sudo -n docker` (no password) for that user on the server:

   ```bash
   bash scripts/stream-image.sh --dry-run app-server deploy-app.sh --line demo-uiux
   bash scripts/stream-image.sh app-server deploy-app.sh --line demo-uiux
   bash scripts/stream-image.sh grey iss-api.sh rp-adapter.sh
   ```

   `app-server` and `grey` are ssh names of servers. Each SOURCE is a kit script next to
   the helper: `deploy-app.sh` (with `--line client-stable-uiux` or `--line
   demo-uiux`; without it, the default line of `deploy-app.sh`), `iss-api.sh`,
   `rp-adapter.sh` or `oracle-view.sh`. The helper reads the pins from these
   files, so each pin stays in one place. For an image that no kit script pins,
   give `--image REPOSITORY:TAG@sha256:HEX`, once for each image.
   `--platform linux/ARCH` (default `linux/amd64`) applies to every `--image`:

   ```bash
   bash scripts/stream-image.sh grey \
     --image perodua-deploy.novutal.com/rp-adapter:v0.8.0-oracle2@sha256:9df3d38f91cf9ea110c152343b969f94997bef5a649e95a6a3b267a4b1f378fa
   ```

   `oracle-view-stream.sh` runs this helper with the source `oracle-view.sh`.
   When the pinned image is not on the Mac, the helper pulls it there. It gives
   the image its stream tag, `REPOSITORY:sha256-HEX` (HEX: the 64 digits of the
   pinned digest), streams `docker save` of that tag to `sudo -n docker load` on
   the server, and then checks the image there as the `--no-pull` runs do. It
   stops when a stream tag names another image on the Mac, when an index is not
   of the form below, and when `docker load` on the server prints `Error
   unpacking`. An image that the server has already gets nothing. It checks
   every image on the Mac before it connects to the server: the media type of
   a pin comes from the Mac, or from the registry when the pin is not on the Mac
   yet. It streams nothing when the server uses the classic image store and an
   image is missing there. `--dry-run` does the same checks (also those that
   read the registry) and prints the steps: it pulls, tags, saves, copies,
   loads and removes nothing. ssh runs in batch mode (also `-T -a -x`, no
   forwarding, no local command, `-n` on each check) and sudo with `-n`, so the
   helper never asks. It runs one stream at a time for each server: the host
   name and port that `ssh -G` gives for the ssh name. When a run stops after
   it streamed an image, its message names the image that it stopped at and the
   images that it streamed and checked before.

   `--file` is for a big image over a link that can break (the Odoo image is
   3.42 GB). For each image, the helper saves the stream tag to an archive on
   the Mac (in `$TMPDIR/stream-image-archives/HOST_PORT`, a folder for each
   server, under the name of the stream tag) and records its `shasum -a 256`.
   It copies the archive with `rsync --partial` (the same ssh options) to the
   folder `~/stream-image` (0700) of the ssh user on the server, and
   `sha256sum` there must give the same value. Then it runs `sudo -n docker
   load -i` on that archive and the same check. Only when the check passes does
   it remove the archive on both sides. A run after a break resumes from the
   archive that it kept on the Mac, and rsync uses the part on the server. The
   folder of each server is one run's at a time (the lock of the server), so a
   run to another server never removes or overwrites the archive of a broken
   run. Before the save, `df -Pk` on the Mac must show room for the image (its
   size on the Mac, which is more than its archive); before the copy, `df -Pk`
   on the server must show room for the archive and the image after the load
   (on the file systems of `~/stream-image` and of the Docker root folder that
   `docker info` gives). An archive holds the secrets of its image (such as
   the mail and Oracle settings of an Odoo image): for a pin that the server
   has, a `--file` run removes the archive that an earlier `--file` run kept,
   on both sides, and a run without `--file` does so when the Mac kept one. The
   server needs `rsync` and `sha256sum`.

   With Docker alone, the stream of one image is these commands; each
   `--no-pull` run prints them with the values of its pins:

   ```bash
   docker pull --platform linux/amd64 IMAGE
   docker tag REPOSITORY@DIGEST REPOSITORY:sha256-HEX
   docker save REPOSITORY:sha256-HEX | ssh grey 'sudo -n docker load'
   ```

2. On each server, with the options of the run:

   ```bash
   # app-server, not the grey App while owner rule C1 holds:
   sudo bash deploy-app.sh --no-pull --non-interactive --line demo-uiux --config /root/app.env --dir /opt/perodua-app-demo
   # grey:
   sudo bash iss-api.sh install --no-pull --non-interactive
   sudo bash rp-adapter.sh install --no-pull --non-interactive
   ```

Before the first change, each `--no-pull` run finds each pinned image by its
digest reference (`REPOSITORY@sha256:` and the pinned digest). It checks that
the registry digest of the image, and on the containerd image store also its
ID, is the pinned digest. Then it starts the image once, with no pull and no
network (`docker run --rm --pull never --network none --entrypoint sh IMAGE -c
:`), so that an image whose layers did not unpack stops the run. Each image has
a shell: the Odoo image and the web image start with a shell script, the
`compose.yml` of `iss-api.sh` runs `sh`, and the adapter image has `sh` (the
Odoo, web and adapter images of grey v0.60.0 started so on the Mac,
2026-11-10). When an image is not there, or does not start, the run stops
before any change (no file in `--dir`, no container, volume, network or
database change, exit status 1, or 3 for `rp-adapter.sh`) and prints the
commands for the Mac. `iss-api.sh status` and `rp-adapter.sh status` show the
result of the check of the digest in their `Local:` line.

- `deploy-app.sh`: each container that it starts through Compose gets `--pull
  never`: the one-off containers of the checks, of the module upgrade and of
  the backup of `--upgrade`, the App, and the App that starts again after a
  failed `--upgrade` or `--replace`. `docker compose run` has `--pull` from
  Docker Compose 2.32.2: with an older Compose the run stops before any change.
  `KIT_NO_PULL=1` also gives `--release-queued-mail` and `--send-test-mail`
  `--pull never` (the option `--no-pull` belongs to a deployment only). Each
  `deploy-app.sh` step that a no-pull run prints (to finish a stopped
  `--upgrade`, to run `--init-db` again, to release the held mail) is `sudo env
  KIT_NO_PULL=1 bash deploy-app.sh ...`: the plain command pulls, and the
  registry asks for its password. The way back to the release before a no-pull
  `--upgrade` (also step 5 of its `restore.txt`) says that the images of that
  release must be on the server (streamed from the Mac when they are not), and
  that its scripts folder must come from a kit version with `--no-pull`.
  `--mail` asks questions, so it stops with `--no-pull`.
- `service.sh reset` with `KIT_NO_PULL=1` (`sudo env KIT_NO_PULL=1 bash
  service.sh --role app reset --confirm DATABASE`; not on the grey App while
  owner rule C1 holds): its settings check, `deploy-app.sh --check-config` with
  the variable, also checks both pinned images of the line as above, before
  the reset stops the App or deletes anything. When an image is missing, the
  reset stops there and changes nothing. The reset never asks (as
  `--non-interactive`: it needs `--confirm`), the container that empties the
  database starts with `--pull never`, and the `deploy-app.sh --init-db` after
  it runs with the variable.
- `iss-api.sh`: `start`, `restart` and `gen-key` never pull (`up --pull never`).
- `rp-adapter.sh`: `KIT_NO_PULL=1` also covers `health`, `survey`, `export`,
  `api-health` and `run`: each checks the image the same way before it runs the
  adapter. The adapter always runs with `--pull never`.

The classic image store keeps no registry digest for an image from `docker
load`. On that store a `--no-pull` run uses only an image that a pull brought
before, and otherwise stops with a message, before any change. The helper
agrees: it streams nothing to such a server. To switch an engine to the
containerd image store, see [Install from a streamed image](#install-from-a-streamed-image).

A pin is one image manifest, or an index (a multi-platform pin). The helper
streams an index only when its one image is the platform (`linux/amd64`) and
each other entry is an attestation manifest (platform `unknown/unknown`,
annotation `vnd.docker.reference.type: attestation-manifest`). BuildKit pushes
that index for a build with provenance, and the pull on the Mac for
`linux/amd64` brings the image and its attestation manifest. The helper reads
the entries from the registry with the login of the Mac (`docker buildx
imagetools inspect`, also in a dry run, and before the pull when the pin is not
on the Mac), and checks that the index there has the pinned digest. It stops
before the server for any other index, because `docker save` needs every entry
of an index on the Mac.

`docker save` of the stream tag has no `--platform`. Without it, the archive
holds the index itself: on the server (containerd image store) `docker image
inspect REPOSITORY@DIGEST` finds the image, its ID and its registry digest are
the pinned digest, and the image starts. With `docker save --platform
linux/amd64`, the archive holds the manifest of that platform instead of the
index: the server has the image under the stream tag, but with the digest of
that manifest as its ID, so the digest reference finds no image and a
`--no-pull` run stops. Docker Compose with `--pull never` starts a loaded
index by the pin. (A lab of throwaway engines, Docker 29.8.2 on the Mac and
29.9.3 on the server, 2026-11-10.)

Of the pins of the kit scripts (2026-11-10), these are an index of the
`linux/amd64` image and its attestation manifest: `iss-api.sh`
(`sha256:5b8a32cc...`), `rp-adapter.sh` (`sha256:6c5fc88a...`), and the Odoo
image of each line of `deploy-app.sh` (`client-stable-uiux-v1.2.2`,
`sha256:772500ec...`; `demo-uiux-grey-v0.56.1`, `sha256:74286eb8...`). The two
web images of `deploy-app.sh`, the pin of `oracle-view.sh`, the Odoo image
(`cc0bc93d...`) and the web image (`468b48c3...`) of grey v0.60.0 and the
adapter `v0.8.0-oracle2` (`9df3d38f...`) are each one manifest.

These paths of the kit still pull an image that is missing. No `--no-pull` run
starts them:

- `service.sh --role app start` and `restart` (Compose pulls a missing image;
  it never asks), and `service.sh reset` without `KIT_NO_PULL=1`. These
  commands stay as in v1.2.1, so that `restore.txt` can run them from the
  scripts folder of either release.
- The `rollback.sh` that `deploy-app.sh --replace` writes, and the steps in the
  `restore.txt` of `deploy-app.sh --upgrade`.
- `https.sh`: lego and acme.sh from Docker Hub, when they are not on the server.

So keep the images on the server while a deployment uses them.

## Operations

Back up the database on the DB server and the filestore volume on the App server.
Services start again after a reboot, except an App you stopped with `service.sh`.
This setup serves HTTP only; add HTTPS before production, for example with
[https.sh](#https).

## Two environments on one server

From v1.0.4, two separate systems can run on one App server under one host
name, for example `/dev/` and `/uat/`: two deployments, each with its own
directory, project name, database, web port and `PUBLIC_ROOT`, behind F5 or an
nginx that sends each path to its port. See
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#two-environments-on-one-server-by-path-dev-uat).
v1.0.3 does not support it.

## Sign in once (v1.0.5)

From v1.0.5, users sign in one time, on `stgiss.perodua.com.my`. The module host
names hand that sign-in over: `stgissrp` (Perodua SPD; from v1.2.0 the two
RESOURCES PLANNING workspaces, Master and Operation), `stgisssp` (Supplier
Portal) and `stgisscp` (Customer Portal). Each name shows only its own module.

- **Prerequisite:** `PUBLIC_BASE_URL` in `app.env` is the `https://` address of
  the sign-in host. For the grey environment (`/dev`) that is
  `PUBLIC_BASE_URL=https://stgiss.perodua.com.my/dev`. With an empty value, an
  `http://` value, another host name or a port other than 443, the hand-over
  stays off: each name keeps its own password sign-in, as in v1.0.4, and
  `deploy-app.sh` prints a warning.
  After you change the value, run `deploy-app.sh` again (`--upgrade` when you
  move to a new release).
- **Sign in at stgiss:** `https://stgiss.perodua.com.my/dev/app/`. After the
  sign-in, stgiss shows no module, but links to the modules the user may open.
- **Module names send users to stgiss:** a module name without a sign-in sends
  the browser to stgiss, and back after the sign-in. A password sign-in on a
  module name is refused.
- **One sign-out ends all names:** a sign-out on any name ends the sign-in on
  stgiss and on every module name. A new sign-in of the same user, on another
  computer or browser, also ends it.
- **Support:** sign in at stgiss, or through the SSH tunnel
  (`http://localhost:8110/dev/app/`). The tunnel keeps the password sign-in and
  shows all modules.
- **From v1.2.2:** stgiss signs the module names in with OpenID Connect, and
  also WOM and TMS. The ticket of v1.0.5 to v1.2.1 is only a way back, until
  after SIT. A front must keep the cookie `__Host-perodua_bind_<env>` and pass
  the `Origin` and `Sec-Fetch-*` headers unchanged. See
  [What v1.2.2 changes](#what-v122-changes).

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#sign-in-once-on-stgiss-v105).

## Outgoing email (v1.2.2 or later)

Odoo sends no email until outgoing email is configured. **It needs Client
Stable UIUX v1.2.2 or later**, the release of this kit. v1.2.1 has no mail
code: the `deploy-app.sh` of its `scripts` folder does not ask, and stops with
`needs client-stable-uiux v1.2.2 or later` on the settings below, `--mail` and
`--send-test-mail`. Configure outgoing email after the upgrade to v1.2.2.

Get these from the mail administrator (for the client: client IT):

- the SMTP server (host name or IP address) and its port;
- the encryption: STARTTLS (port 587), SSL/TLS (port 465), or none (port 25,
  only for an internal relay that accepts this App server without sign-in);
- the sign-in user and its password, unless the relay needs no sign-in;
- the sender address that the server lets the App use;
- an open firewall from the App server to that port.

**On the first run**, after "Who may open the web page?", `deploy-app.sh` asks
`Configure outgoing email now? [y/N]`. **On a deployment that runs**, run:

```bash
sudo bash deploy-app.sh --mail
```

It asks these questions, in this order. Enter keeps the value in brackets; `-`
empties a value that may be empty.

1. The SMTP server. `-`, then `y`, switches outgoing email off.
2. The encryption: `1` STARTTLS (port 587), `2` SSL/TLS (port 465) or `3`
   None (port 25, an internal relay only).
3. The port. The default comes from the encryption.
4. The sign-in user. Enter (with none saved) or `-` is no sign-in: the saved
   password is then deleted. Not asked with None: the password would cross the
   network as plain text.
5. The password, hidden. Enter keeps the saved one.
6. The sender address of every email.
7. The sender name of every email. Enter (with none saved) or `-` keeps the
   author's name. The author stays in Reply-To.
8. `Send every email to one test address? [Y/n]`. `Y` asks for the address:
   every email then goes to that address only, with its real recipients
   before the subject (`[TEST for a@x, b@y]`). `n` sends each email to its
   real recipients, after you type `SEND REAL MAIL`. Keep a test address on
   DEV and UAT.

Then the run deploys as usual and recreates the containers: the App is down for
about a minute. The answers are saved in `/opt/perodua-app/app.env`, and the
password in `/opt/perodua-app/secrets/smtp_password` (only root can open the
folder). Send a test email:

```bash
sudo bash deploy-app.sh --send-test-mail you@perodua.com.my
```

With a test address, the email goes to the test address. If it does not
arrive, the output gives the reason; check the answers with `--mail`, and the
firewall.

**The mail that waited.** When the outgoing email settings change (also when
the test address goes off), Odoo holds the mail that waited in the queue. It is
in Settings > Technical > Emails, with the status Delivery Failed. Review it,
then Retry or Cancel it. While a test address is set, Retry sends it there.

**Without a terminal**, write the settings into `app.env` (see
`scripts/app.env.example`), with the password alone in a file of its own, and
run `sudo bash deploy-app.sh --non-interactive`. There is no password option: a
command line shows in `ps` and in the shell history.

```
SMTP_HOST=relay.perodua.local
SMTP_ENCRYPTION=starttls
SMTP_USER=perodua-spd
SMTP_PASSWORD_FILE=/root/smtp-password
SMTP_FROM=no-reply@perodua.com.my
SMTP_FROM_NAME=Perodua SPD
MAIL_REDIRECT_TO=you@perodua.com.my
```

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#outgoing-email-v122-or-later).

## Check the data without the web page

On the DB server (with one server, on that server), this counts the records
behind the main workbench pages straight from the database, archived records
included. Use your database name if it is not `perodua`.

```bash
sudo -u postgres psql -X -P pager=off -d perodua <<'SQL'
SELECT 'Company' AS data, count(*) AS records FROM res_company
UNION ALL SELECT 'Warehouses', count(*) FROM stock_warehouse
UNION ALL SELECT 'Currencies', count(*) FROM res_currency
UNION ALL SELECT 'Products (parts)', count(*) FROM product_template WHERE perodua_item_no IS NOT NULL
UNION ALL SELECT 'BOM List', count(*) FROM perodua_bom
UNION ALL SELECT 'Customer', count(*) FROM res_partner WHERE customer_rank > 0
UNION ALL SELECT 'Supplier', count(*) FROM res_partner WHERE supplier_rank > 0
UNION ALL SELECT 'Sales Order', count(*) FROM sale_order
UNION ALL SELECT 'Purchase Order', count(*) FROM purchase_order
UNION ALL SELECT 'Forecast', count(*) FROM perodua_forecast
UNION ALL SELECT 'IDDI', count(*) FROM perodua_spdio
UNION ALL SELECT 'Campaign', count(*) FROM perodua_campaign
UNION ALL SELECT 'Supplier (EBS)', count(*) FROM perodua_ebs_supplier_mirror
UNION ALL SELECT 'Warehouses (EBS)', count(*) FROM perodua_ebs_branch_mirror
UNION ALL SELECT 'OEM Material (PROMISE)', count(*) FROM perodua_promise_material
UNION ALL SELECT 'Supplier Price List (PROMISE)', count(*) FROM perodua_supplier_pricing
UNION ALL SELECT 'Order Types', count(*) FROM sale_order_type
UNION ALL SELECT 'Customer Type', count(*) FROM perodua_customer_category
UNION ALL SELECT 'Holiday Types', count(*) FROM perodua_holiday_type
UNION ALL SELECT 'Order Cycles', count(*) FROM perodua_order_cycle
UNION ALL SELECT 'Payment Method', count(*) FROM account_payment_term
UNION ALL SELECT 'Retail Price List', count(*) FROM product_pricelist;
SQL
```

The names are the workbench pages the counts belong to. A fresh UAT system
shows 1 for Company (Perodua Parts Sdn Bhd), Warehouses (HQDC) and Currencies
(MYR), 2 for Order Types (Export Order and IHC / Engineering Order, from
v1.2.0) and 0 for everything else.

## Stop, start and reset

`service.sh` stops and starts the services without deleting anything. To stop
everything, stop the App first, on the App server:

```bash
sudo bash service.sh --role app stop
```

Then, on the DB server:

```bash
sudo bash service.sh --role db stop
```

To start again, run `start`: the database first, then the App. `restart` and
`status` work the same way. To stop only the App, leave the database running.
`start` checks the database first and refuses if it is not reachable or not set
up. A stopped App stays stopped after a reboot until you start it; PostgreSQL
starts again with the server.

To go back to a fresh UAT system, run this on the App server only:

```bash
sudo bash service.sh --role app reset
```

It shows its plan and asks you to type the database name. Then it stops the
App, deletes all data in the database and all attachments, and runs
`deploy-app.sh --init-db` again, which takes several minutes and may ask for
the registry account like the first deployment. The database, its login and
password, the web port and the other settings stay, also the outgoing email
settings and the SMTP password (v1.2.2 or later). `whadmin`, `admin1` and
`admin2` get the password `perodua` again. The reset installs the release of
the `scripts` folder you run it from, so it also moves a system set up with an
earlier version to this one. If it stops part-way, solve the problem it shows
and run it again.

## Upgrade to a new release

An upgrade keeps the data. For the move to v1.2.2, follow
[the steps below](#upgrade-an-app-server-to-v122). Put the `scripts`
folder of the new release next to the old one, and keep the old one. Then run
this on the App server, from the new folder:

```bash
sudo bash deploy-app.sh --upgrade
```

Add `--dir PATH` for a directory other than `/opt/perodua-app`. The settings
come from `app.env` there. The upgrade goes ahead only when:

- the directory runs the same project and the same database (server, port,
  name and user). Its `.deployment-identity` differs from the new one only in
  the release;
- the new release has the same Odoo modules (the database check with the new
  image reports `READY` with the same module fingerprint), or the release
  upgrades the modules of this database. See
  [Module upgrade](#module-upgrade--u). v1.2.2 has other modules than
  v1.2.1: the move to it runs a module upgrade.

Then it stops the App and saves the database (`pg_dump -Fc`) and the
attachments in `/opt/perodua-app/backups/TIME-OLD_RELEASE/` (or in a folder
that you give with `--backup-dir PATH`). If the backup fails, it starts the old
App again and stops. Then it deploys the new release with the usual checks.
`restore.txt` in the backup folder gives the commands that put the data back.
Before the App stops, the check also counts the locks that the restore of
this database can take (`Locks for the way back: ...`), with the room that the
DB server has for them.

If it stops before the switch, the directory and its App stay as they were. If
it stops later, it tells you the state of the server and the ways back:

- To go back to the old release with the current data, copy
  `deployment-identity` and `app.env` from the backup folder back into the
  directory (as `.deployment-identity` and `app.env`), then run
  `sudo bash deploy-app.sh` from the old release's `scripts` folder, without
  `--upgrade`. The message prints these commands.
- To also put back the data from before the upgrade, follow `restore.txt`
  instead. It also ends every sign-in: all users sign in again.

After a module upgrade, such as the move to v1.2.2, the first way does not
exist: the old release cannot run on the upgraded database, and `restore.txt`
is the only way back. See [Module upgrade](#module-upgrade--u).

Before it stops the App, `--upgrade` checks that the backup folder's disk has
room for the size of the database and of the attachments, and stops if not.
The App is down while the backup runs, so run it in `tmux` or `screen`: a lost
SSH session stops the upgrade (before the switch, the old App starts again).

Uninstall deletes `/opt/perodua-app` and the backups in it: copy them elsewhere
first. See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#upgrade-to-a-new-release-keeping-the-data-deploy-appsh---upgrade).

### Module upgrade (-u)

A release with other Odoo modules (from v1.2.0) upgrades the modules of the
database in the same `--upgrade`. It does this only when:

- the database has the modules of v1.2.1 (module fingerprint
  `d7335a5c60803bc8be0f227d80c21639`), and the directory runs v1.2.1;
- the database is a UAT database that `--init-db` set up, without sample data
  and without `perodua_demo_client`. A restored database is refused;
- the DB server has room for the locks of the way back: `restore.txt`
  restores the database in one transaction (see
  [The lock table of the way back](docs/DEPLOYMENT.md#the-lock-table-of-the-way-back));
- the checks of [the module upgrade](docs/DEPLOYMENT.md#module-upgrade--u)
  find no other problem.

A module upgrade asks you to type the database name. With `--non-interactive`,
give it with `--confirm DATABASE`. When the retired modules left data (the
check lists it), add `--drop-retired-data` after the owner agreed: the rows are
saved as CSV in the backup folder (`retired-data.tar.gz`) before the upgrade
deletes them.

After the backup, with the App stopped, the upgrade checks the database
again: users could write while the first checks ran. Retired data written in
that time also needs `--drop-retired-data`. If this check refuses, the old App
starts again and the backup stays. Then the upgrade marks the database, removes
the containers of the old release and runs the module upgrade once. **From the
mark on, the old release cannot run on the database.** If the upgrade stops
after the mark, it does not start the old App again: the only way back is
`restore.txt` in the backup folder, all of its steps.

**Point of no return.** Go back with `restore.txt` only before users write data
with the new release. All data written after the backup is lost by the
restore. After that point, fix forward.

After the module upgrade, every mail that waits in the mail queue (state
Outgoing) is held: the mail that the upgrade queued, and the mail that waited
in the queue before it. Mail in another state stays as it is. The mail that
the upgrade to v1.2.1 held, when its `--release-queued-mail` did not run,
stays held with it. Review the held mail (step 13 below lists it without the
web page; in Odoo it is in Settings > Technical > Emails, with the status
Delivery Failed), then send it:

```bash
sudo bash deploy-app.sh --release-queued-mail
```

Odoo then sends the released mail with its mail queue. With outgoing email on
(v1.2.2 or later), it goes out through the SMTP server: to the test address
while `MAIL_REDIRECT_TO` names one. This hold is a step of the upgrade. Odoo
itself holds the queue when the outgoing email settings change
([Outgoing email](#outgoing-email-v122-or-later)).

## Upgrade an App server to v1.2.2

These steps move a server from v1.2.1 to v1.2.2. v1.2.2 has other Odoo modules
than v1.2.1, so the upgrade runs a **module upgrade** (`-u`): it saves the
database and the attachments, upgrades the modules of the database one time,
checks the result and starts v1.2.2. The data stays. Do the steps on the App
server. The DB server needs a step only when its lock table is too small for
the way back (see "Before you start").
The commands use the deployment directory `/opt/perodua-app` and the database
name `perodua`: if yours are others, use them in their place.
[Upgrade to a new release](#upgrade-to-a-new-release) and
[Module upgrade](#module-upgrade--u) tell what `--upgrade` checks.

**Before you start.**

- **The release.** Show the release that the directory runs:

  ```bash
  sudo grep -E '^(release|revision)=' /opt/perodua-app/.deployment-identity
  ```

  It must show `release=client-stable-uiux-v1.2.1`. For an earlier release,
  first do [From an earlier release](#from-an-earlier-release).
- **The database.** The module upgrade takes only a UAT database that
  `deploy-app.sh --init-db` set up, without sample data. It refuses a restored
  database.
- **The registry account** for `perodua-deploy.novutal.com`: the upgrade can
  ask for it.
- **The owner's agreement.** The upgrade applies the changes in
  [What v1.2.2 changes](#what-v122-changes). After the upgrade, every user
  signs in one time again.
- **The front.** When a WAF, F5 or another front is between the browsers and
  this server, its owner must confirm the two items of v1.2.2 in
  [Behind a WAF or another front proxy](#behind-a-waf-or-another-front-proxy):
  the cookie `__Host-perodua_bind_<env>` stays as it is, and the `Origin` and
  `Sec-Fetch-*` headers pass unchanged. Otherwise nobody can sign in after the
  upgrade.
- **A time when nobody works in the system.** The App is down during step 12:
  for the backup, the module upgrade and the start of v1.2.2. The backup time
  increases with the size of the database and of the attachments. The module
  upgrade loads every installed `perodua_*` module again; the script stops it
  after `INIT_TIMEOUT` seconds (3600, one hour, unless `app.env` has another
  value). Tell the users before you start.
- **The mail queue.** After the module upgrade, every mail that waits in the
  mail queue (state Outgoing) is held until the owner's review (step 13): the
  mail that the upgrade queues, and the mail that waits in the queue before
  the upgrade. This counts the mail that waits now, on the DB server (with
  one server, on that server):

  ```bash
  sudo -u postgres psql -X -At -d perodua -c "SELECT count(*) FROM mail_mail WHERE state = 'outgoing'"
  ```

  When it is not 0, tell the owner before the upgrade: after the upgrade,
  Odoo does not send this mail until the owner releases it. The count can
  change until the App stops in step 12, because the old release works on
  its mail queue while it runs.

  The mail that the upgrade to v1.2.1 held is still held when its
  `--release-queued-mail` did not run (v1.2.1 has no outgoing email). The
  upgrade keeps it held, and step 13 sends it with the mail of this upgrade.
  This counts it:

  ```bash
  sudo -u postgres psql -X -At -d perodua -c "SELECT count(*) FROM mail_mail WHERE state = 'exception' AND failure_reason LIKE 'Held by deploy-app.sh%' AND id IN (SELECT json_array_elements_text(value::json->'held_mail')::bigint FROM ir_config_parameter WHERE key = 'perodua.kit_upgrade')"
  ```
- **The data that the upgrade changes.** Count it on the DB server (with one
  server, on that server), and tell the owner the numbers before the upgrade.
  These commands change nothing.

  - **Holidays.** The upgrade moves each holiday that has no calendar to the
    Public Holiday list, a page that this line does not show. An Approved
    holiday also becomes an Approved Holiday line on the calendars of its
    year. Then the upgrade deletes the holidays that have no calendar and
    calculates the planning dates again: `module-upgrade.log` names each
    date that moves. A calendar that a user makes after the upgrade gets no
    holiday by itself.

    ```bash
    sudo -u postgres psql -X -At -d perodua -c "SELECT approval_state, count(*) FROM resource_calendar_leaves WHERE perodua_is_operational_holiday AND calendar_id IS NULL AND resource_id IS NULL GROUP BY 1 ORDER BY 1"
    ```

    It shows one line for each state, such as `approved|15`. No line: no
    holiday moves.
  - **Price discount.** On a fixed price rule, Price discount becomes an
    amount: the Price of the rule, for order lines and campaigns, is
    Selling price minus Price discount. In v1.2.1 a fixed price rule did not
    use its Price discount. A Price discount above the Selling price gives
    0.00, and a Save of such a rule is refused until its Price discount is
    between 0 and the Selling price. The upgrade changes no rule, and
    `module-upgrade.log` names the rules.

    ```bash
    sudo -u postgres psql -X -At -d perodua -c "SELECT count(*) FILTER (WHERE price_discount > 0), count(*) FILTER (WHERE price_discount > 0 AND price_discount > fixed_price), count(*) FILTER (WHERE price_discount < 0) FROM product_pricelist_item WHERE compute_price = 'fixed'"
    ```

    It shows three numbers, such as `0|0|0`: the rules whose price goes
    down, the rules whose price becomes 0.00, and the rules whose price goes
    up. When a number is not 0, the owner decides about these rules before
    the upgrade.
  - **The branch running series.** The upgrade deletes the INVOICE
    (`account.move`), DTS and TDI rows of the branch running series of each
    warehouse. The numbers that they gave stay. A new customer invoice or
    credit note of the branch then takes the next number of its journal,
    and a new DTS or TDI the next number of the global series.

    ```bash
    sudo -u postgres psql -X -At -d perodua -c "SELECT sequence_code, count(*) FROM perodua_branch_sequence WHERE sequence_code IN ('account.move', 'perodua.dts', 'perodua.tdi') GROUP BY 1 ORDER BY 1"
    ```

    No line: no row goes. After the upgrade, one click on Provision Branch
    Sequences of a warehouse adds a row for each new document type (about
    12). New numbers then start for these types at that warehouse. Tell the
    owner before the first click.
  - **The monthly ECC / ECCT job and EBS.** Its next run on the 1st puts the
    IDDIs and the job orders of the whole month before on POs, and sends
    the POs to EBS (see "The monthly ECC / ECCT job" in
    [What v1.2.2 changes](#what-v122-changes)). This shows whether the job
    is on (`t`) and its next time (UTC), then the integration mode:

    ```bash
    sudo -u postgres psql -X -At -d perodua -c "SELECT c.active, c.nextcall FROM ir_cron c JOIN ir_model_data d ON d.model = 'ir.cron' AND d.res_id = c.id WHERE d.module = 'perodua_supplier_execution' AND d.name = 'cron_supplier_half_month_cycle'"
    sudo -u postgres psql -X -At -d perodua -c "SELECT key, value FROM ir_config_parameter WHERE key LIKE 'perodua_integration.mode%' ORDER BY key"
    ```

    No line for the mode is `mock`. With `live`, the POs go to the real
    EBS. The owner decides whether this job runs on this system.
- **The way back is the backup.** After the upgrade, the release that ran
  before cannot run on the database. See "The way back" at the end.
- **The lock table of the DB server.** The way back restores the database in
  one transaction. Until it ends, it can hold a lock on each table, index,
  sequence, constraint and type of the database, and on some system tables:
  about 11,100 for an Odoo database of this project. With a margin of 1,000
  for the other sessions, `max_locks_per_transaction` x (`max_connections` +
  `max_prepared_transactions`) must be about 12,100 or more. Step 11 counts it
  and refuses the upgrade before anything changes when the room is too small.
  PostgreSQL's defaults (64 and 100) give room for 6,400: too few. The DB
  servers of this project use 128 (room for 12,800 with 100 connections);
  `deploy-db.sh` sets it on a new DB server. Show the value and the room, on
  the DB server (this changes nothing):

  ```bash
  sudo -u postgres psql -X -At -c "SELECT current_setting('max_locks_per_transaction'), current_setting('max_connections'), current_setting('max_prepared_transactions'), current_setting('max_locks_per_transaction')::int * (current_setting('max_connections')::int + current_setting('max_prepared_transactions')::int)"
  ```

  It shows `max_locks_per_transaction|max_connections|max_prepared_transactions|room`,
  such as `64|100|0|6400`. Only when the first number is less than 128, set
  128. Never lower a higher value. Do it when nobody works in the system:

  1. On the App server, in the `scripts` folder of the release that runs,
     stop the App:
     `sudo bash service.sh --role app --dir /opt/perodua-app stop`
  2. On the DB server, set the value for the PostgreSQL 16 cluster `main` of
     `deploy-db.sh` (it writes `/etc/postgresql/16/main/postgresql.conf`; for
     another `PG_CLUSTER` in its `deploy.conf`, use that name):
     `sudo pg_conftool 16 main set max_locks_per_transaction 128`
  3. On the DB server, in the `scripts` folder of `deploy-db.sh`, restart
     PostgreSQL: `sudo bash service.sh --role db restart`
  4. On the DB server, run the query above again. It shows `128|100|0|12800`
     (with 100 connections and 128).
  5. On the App server, start the App:
     `sudo bash service.sh --role app --dir /opt/perodua-app start`

  On the sandbox, the App was down for about 20 seconds for these steps.
  When the refusal of step 11 names another value (a database that needs
  more, or fewer connections), set that value instead, only when the first
  number is less than it.

**The new `scripts` folder.** Start in the folder that holds the old `setup`
folders. Keep them: the way back uses the folder of the release that runs now.

1. Start a `tmux` session, so that a lost SSH connection does not stop the
   upgrade (`screen` also works). After a lost connection, connect again and
   run `tmux attach -t upgrade`. If `tmux` is missing, first run
   `sudo apt-get install -y tmux`.

   ```bash
   tmux new -s upgrade
   ```

2. Download the new release:

   ```bash
   curl -fL https://api.github.com/repos/jhchong0405/perodua-server-dependencies/tarball/main -o setup-v1.2.2.tar.gz
   ```

3. Make a new folder for it, next to the old ones:

   ```bash
   mkdir setup-v1.2.2
   ```

4. Unpack the release into the new folder:

   ```bash
   tar -xzf setup-v1.2.2.tar.gz -C setup-v1.2.2 --strip-components=1
   ```

5. Go to its `scripts` folder. All the commands below run there.

   ```bash
   cd setup-v1.2.2/scripts
   ```

6. Make sure that the folder pins v1.2.2:

   ```bash
   grep -E '^(RELEASE|REVISION)=' deploy-app.sh
   ```

   It shows `RELEASE=client-stable-uiux-v1.2.2` and
   `REVISION=ecd966496435b9999da2624ba8cdc349bce3f852`. If it shows another
   release, stop: these steps are for v1.2.2.

With git, in place of steps 2 to 5:
`git clone https://github.com/jhchong0405/perodua-server-dependencies.git perodua-v1.2.2`,
then `cd perodua-v1.2.2/scripts`. Do not run `git pull` in an old folder.

**The settings and HTTPS.** v1.2.2 uses the settings and the four host names
of v1.2.1. These steps make sure that they are still correct.

7. Show the address that browsers use:

   ```bash
   sudo grep -E '^(PUBLIC_ROOT|PUBLIC_BASE_URL)=' /opt/perodua-app/app.env
   ```

   The grey environment shows `PUBLIC_ROOT=/dev` and
   `PUBLIC_BASE_URL=https://stgiss.perodua.com.my/dev`. If `PUBLIC_BASE_URL`
   is missing or has another value, edit the file
   (`sudo nano /opt/perodua-app/app.env`) and set
   `PUBLIC_BASE_URL=https://stgiss.perodua.com.my/dev`. Its path must be the
   same as `PUBLIC_ROOT`. Keep another value only if the sign-in hub must stay
   off, for example without HTTPS: then each host name keeps its own password
   sign-in, and WOM and TMS cannot sign in through stgiss.

8. Check the settings with the new scripts. This changes nothing:

   ```bash
   sudo bash deploy-app.sh --check-config --dir /opt/perodua-app
   ```

   It shows `Configuration valid for client-stable-uiux-v1.2.2. Nothing was changed.`
   A line `Warning: PUBLIC_BASE_URL ...` tells you that the hand-over stays
   off, and why. Correct the value (step 7) and do this step again.

9. Show the HTTPS routes and the certificate. This changes nothing:

   ```bash
   sudo bash https.sh status
   ```

   The routes must send all four names, `stgiss`, `stgissrp`, `stgisssp` and
   `stgisscp` (`.perodua.com.my`), with the path `/dev/`, to the App's port
   (`8110`), each with `port listening: yes`. The certificate must cover them:
   there is no `does NOT cover` line. v1.2.2 needs no other route. If a name
   is missing, see [HTTPS](#https) first. The `nginx:` line can end with
   `(the routes or https.sh changed since: apply)`: the `https.sh` of this
   folder is newer than the one that wrote the configuration.

10. Only when step 9 showed `(the routes or https.sh changed since: apply)`:
    apply the HTTPS configuration of the new folder.

    ```bash
    sudo bash https.sh apply
    ```

    The routes stay as they are. This `https.sh` also makes nginx close the
    connection on port 443 for a host name that is not in the table and for
    the server's IP address. Before you apply, make sure that no monitor,
    health check or front calls port 443 with the IP address or with another
    name (see [HTTPS](#https)). The command ends with
    `nginx serves HTTPS for:` and the routes. From now on, run `https.sh` from
    the new folder.

**The upgrade.**

11. Start the upgrade, in the `tmux` session:

    ```bash
    sudo bash deploy-app.sh --upgrade --dir /opt/perodua-app
    ```

    When it asks, enter the registry username and password. The first part
    changes nothing, and the App keeps running. The script:

    - names the two releases
      (`Upgrade of /opt/perodua-app from client-stable-uiux-v1.2.1 (...) to client-stable-uiux-v1.2.2 (...)`)
      and pulls the v1.2.2 images;
    - checks the database with them. It shows
      `Database perodua has the modules of client-stable-uiux-v1.2.1 (fingerprint d7335a5c60803bc8be0f227d80c21639). client-stable-uiux-v1.2.2 has other modules: this upgrade runs a module upgrade (-u) of 30 modules. N attachments.`
      The first release is the one that runs now. A database that `--init-db`
      set up has 30 modules to upgrade;
    - counts the locks of the way back. It shows
      `Locks for the way back: restore.txt step 3 restores database perodua in one transaction and can lock up to N objects (...). With a margin of 1000 it can need M. The DB server has room for R: max_locks_per_transaction ...`.
      When R is less than M, it stops with
      `Database preflight: module upgrade refused: the way back can fail. ...`,
      followed by the steps that set the value it names on the DB server (as
      in "Before you start"). Do them, then do step 11 again;
    - counts the data of the modules that v1.2.0 retired. v1.2.1 removed them,
      so `Retired data: none.` is the usual answer. If it lists tables,
      columns or attachments with a count, it stops with `The module upgrade deletes the retired data above`: get
      the owner's agreement, then run the same command again with
      `--drop-retired-data` at the end. The rows are then saved as CSV in the
      backup folder (`retired-data.tar.gz`) before the upgrade deletes them;
    - checks the modules of v1.2.2. It shows
      `UAT guard: accepted: of at most N modules Odoo could install, none is perodua_demo_client and none relies on it`;
    - prints the plan of the module upgrade, with the point of no return, and
      asks `Type perodua to start the module upgrade:`.

    A line `Database preflight: module upgrade refused: ...` gives a reason
    why this database cannot take the module upgrade. A stop in this part
    ends with `Nothing was changed: /opt/perodua-app still runs client-stable-uiux-v1.2.1.`
    To stop at the question, press Enter without the name: the same line
    shows.

12. Type the database name (`perodua`) and press Enter. From here the App is
    down. The script:

    - checks that the disk has room for the backup, then stops the App;
    - saves the database (`database.dump`, `pg_dump -Fc`), the attachments
      (`filestore.tar.gz`), the old `deployment-identity` and `app.env`, and
      `restore.txt` in `/opt/perodua-app/backups/TIME-OLD_RELEASE/`, for
      example `TIME-client-stable-uiux-v1.2.1/`. It shows
      `Backup complete in ...` and prints `restore.txt`;
    - checks the database again, now that nothing writes to it
      (`Database perodua: the same modules to upgrade, and still no retired data.`).
      If this check refuses, the old App starts again and the backup stays;
    - marks the database and removes the containers of the old release
      (`Removing the containers of client-stable-uiux-v1.2.1 ...`). **From
      here on the old release cannot run on the database**, and the script
      does not start it again;
    - upgrades the modules one time
      (`Upgrading the Odoo modules of perodua (-u, at most INIT_TIMEOUT=3600 seconds).`).
      This is the long step. To follow it, open a second terminal and run
      `sudo tail -f` on the `module-upgrade.log` that the line names;
    - checks the result (`The upgraded database passed its checks.`). Before
      that, it gives each scheduled action the on/off flag that it had before
      the upgrade (`Cron jobs: N flags put back as before the upgrade.`), keeps
      the pulls that read a mock feed off
      (`Cron jobs: ... stays off: it reads the mock feed while its system resolves to mock.`),
      names the scheduled actions that are new, and holds every mail that
      waits in the mail queue
      (`Mail held (state exception) until deploy-app.sh --release-queued-mail: N that the upgrade queued, M that waited in the queue before it.`).
      Between the stop of the App and this hold, Odoo's mail queue does not
      run: the module upgrade runs no scheduled action;
    - writes the files of v1.2.2 into the directory, starts v1.2.2 and does
      the usual self-check.

    When the upgrade is successful, the output shows these lines, and no
    `Warning: PUBLIC_BASE_URL` line:

    ```
    Deployment verified: client-stable-uiux-v1.2.2 (ecd966496435b9999da2624ba8cdc349bce3f852)
    Upgraded from client-stable-uiux-v1.2.1. The data as it was before: /opt/perodua-app/backups/TIME-client-stable-uiux-v1.2.1 (restore.txt explains how to put it back).
    The Odoo modules were upgraded (-u). client-stable-uiux-v1.2.1 cannot run on this database any more: the backup is the only way back, and only until users write data (the point of no return).
    Held mail: N that the module upgrade queued, M that waited in the queue before the upgrade.
    Review the held mail: README.md, "Upgrade an App server to v1.2.2", step 13 lists it with psql on the DB server (in Odoo: Settings > Technical > Emails, status Delivery Failed). Then send it with: sudo bash deploy-app.sh --release-queued-mail --dir /opt/perodua-app
    ```

    The second and third lines name the release that ran before. Write down
    the backup folder of the second line: the way back needs it. The output
    also shows `Outgoing email: off. Configure it with: ...`: v1.2.2 sends no
    email until you configure it (step 13).

    Without a terminal, add `--non-interactive --confirm perodua` to the
    command of step 11: it then does steps 11 and 12 in one run. Log in to the
    registry first (`sudo docker login perodua-deploy.novutal.com`). Without
    `--confirm`, a `--non-interactive` run does the first part and stops
    before the App stops (`A module upgrade needs a confirmation`).

13. The held mail. The line `Held mail:` has two numbers:

    - the mail that the module upgrade queued;
    - the mail that waited in the mail queue before the upgrade (state
      Outgoing), and the mail that the upgrade to v1.2.1 held and that was
      still held.

    When the two numbers are 0, this step is done. If not, the mail is held:
    Odoo does not send it. This lists it, on the DB server (with one server,
    on that server). The column `queued` shows `upgrade` for a mail that the
    upgrade queued, and `before` for a mail that waited before the upgrade:

    ```bash
    sudo -u postgres psql -X -P pager=off -d perodua -c "SELECT m.id, CASE WHEN m.id > (SELECT (value::json->>'mail_max_id')::bigint FROM ir_config_parameter WHERE key = 'perodua.kit_upgrade') THEN 'upgrade' ELSE 'before' END AS queued, g.subject, m.email_to FROM mail_mail m JOIN mail_message g ON g.id = m.mail_message_id WHERE m.state = 'exception' AND m.failure_reason LIKE 'Held by deploy-app.sh%' ORDER BY m.id"
    ```

    In Odoo, the same mail is in Settings > Technical > Emails, with the
    status Delivery Failed (the filter Failed). With `PUBLIC_ROOT` set, the
    public host names do not open Odoo's own pages: use the list above.

    v1.2.2 sends email only through the SMTP server of
    [Outgoing email](#outgoing-email-v122-or-later). Configure it first, with a
    test address (`sudo bash deploy-app.sh --mail`), and send a test email.

    Review the list with the owner. To send the mail, run this on the App
    server, from the new folder:

    ```bash
    sudo bash deploy-app.sh --release-queued-mail --dir /opt/perodua-app
    ```

    It shows `N held mail(s) are queued again (outgoing): A that the module upgrade queued, B that waited in the queue before the upgrade. Odoo sends them with its mail queue.`
    The command queues every held mail again, and no other mail. If the owner
    does not want the mail, do not run the command: the mail stays held.

    While the release mail of an IDDI is held, v1.2.2 shows the Release Email
    of that IDDI as Failed, with the text `Held by deploy-app.sh --upgrade ...`
    as its error (v1.2.2 reads the state of the mail every 15 minutes). Do
    not use **Retry Supplier Email** on such an IDDI before the release: it
    queues a new mail, which is not held, and the supplier then gets the mail
    again after the release.

**When the upgrade stops.** The last lines of the output tell the state of
the server:

| The output says | State | What to do |
| --- | --- | --- |
| `Nothing was changed: /opt/perodua-app still runs ...` | The App of the old release runs. No backup was made. | Solve the cause that the lines above give, then do step 11 again. |
| `The upgrade stopped before the switch: ... still runs ...`, then `The App of ... runs again.` | The App of the old release runs again. A complete backup stays (`The backup in ... is complete and kept.`). | Solve the cause, then do step 11 again. It makes a new backup. |
| `The module upgrade from ... to ... stopped ...`, then the text of `restore.txt` | The database carries the mark of the upgrade, or is partly upgraded. The containers of the old release are removed. No App runs. | Follow "The way back". Then solve the cause (`module-upgrade.log` in the backup folder has the log of `-u`) and do step 11 again. |
| `The module upgrade from ... to ... stopped after the switch.` | The modules are upgraded and checked. The directory names v1.2.2. The start or the self-check of v1.2.2 failed. | Solve the cause, then run `sudo bash deploy-app.sh --dir /opt/perodua-app` from the new folder, without `--upgrade`. It runs no module upgrade again. |

A lost SSH session or Ctrl-C stops the upgrade in the same way. If the module
upgrade stopped at `INIT_TIMEOUT`, follow "The way back", then set a higher
`INIT_TIMEOUT` in `/opt/perodua-app/app.env` (seconds, at most 65535) and do
step 11 again.

**Acceptance.** Use a browser that reaches the HTTPS names. A private window
does not use an earlier sign-in.

14. On the App server, both containers must be `healthy`:

    ```bash
    sudo docker compose -p perodua-client-uiux -f /opt/perodua-app/compose.yml ps
    ```

15. Open `https://stgiss.perodua.com.my/dev/app/` and sign in. A browser that
    was signed in before the upgrade must sign in again: this is correct
    (the binding cookie of v1.2.2). stgiss shows a card for each of the four
    workspaces, with its icon, name and description: RESOURCES PLANNING
    (MASTER), RESOURCES PLANNING (OPERATION), CUSTOMER PORTAL and SUPPLIER
    PORTAL. A workspace that the user may not open shows "No permission". The
    left rail shows one icon for each workspace that the user may open.
16. Open each workspace with its card. Each card opens its own workspace,
    directly on a page of it: RESOURCES PLANNING (MASTER) and RESOURCES
    PLANNING (OPERATION) on `stgissrp`, SUPPLIER PORTAL on `stgisssp` and
    CUSTOMER PORTAL on `stgisscp`. The two RESOURCES PLANNING cards do not
    open the same page. No name asks for the password again, and no page shows
    "Something went wrong" or `binding_missing`. In each workspace, open some
    pages of the left menu: each one shows its list.
17. Open a record that was in the system before the upgrade, for example a
    customer or a part: its data is there.
18. Sign out on one name. Then reload the page of another name: it sends you
    to the sign-in on stgiss.
19. On the App server, check HTTPS again:

    ```bash
    sudo bash https.sh status
    ```

    Each of the four names shows `port listening: yes`. After step 10, the
    `nginx:` line does not end with
    `(the routes or https.sh changed since: apply)`.
20. Only when WOM or TMS is set up for this hub (see
    [What v1.2.2 changes](#what-v122-changes)): open WOM or TMS and sign in.
    It sends you to stgiss and back, signed in. A sign-out on stgiss also
    ends the sign-in on WOM and TMS.
21. Only when steps 14 to 20 are correct: as a user who is not an
    administrator, make a new record on one page and save it.

Step 21 writes data with v1.2.2: it is the point of no return. From then on,
fix forward. Keep the backup folders until v1.2.2 is accepted.

**The way back.** v1.2.1 cannot run on a database that carries the mark of
the upgrade or has the modules of v1.2.2. The only way back is to put the
backup back: the database and the attachments are then as they were when the
App stopped in step 12, and everything written after that is lost. Do it only
before users write data with v1.2.2. Do not copy only
`deployment-identity` and `app.env` back, as after an upgrade with the same
modules: the old release then refuses the database.

Follow `restore.txt` in the backup folder of step 12
(`/opt/perodua-app/backups/TIME-client-stable-uiux-v1.2.1/restore.txt`), all
of its steps, in order, one command at a time. It has the commands with the
real paths. Run steps 1 to 4 in the `scripts` folder of v1.2.2 (`restore.txt`
names it) or of the old release: `service.sh` and `reset_database.py` do the
same in both. Each command must end without an error, with exit status 0
(`echo $?` shows `0`). If one fails, stop: do not run the next step. A failed
step 3, for example, leaves the database empty.

1. Stop the App. It shows `App stopped.`
2. Empty the database. It shows only the `Container ... Creating` and
   `Created` lines of Docker.
3. Restore `database.dump`, with the tools of the Odoo image as the command
   does. The `pg_restore` of the DB server cannot read the file. It shows the
   same Docker lines and two blocks of 7 `perl: warning` lines, one for its
   `pg_restore` and one for its `psql`. Each block starts with
   `perl: warning: Setting locale failed.`, names `LANGUAGE`, `LC_ALL` and
   `LANG`, and ends with
   `perl: warning: Falling back to the standard locale ("C").`. They are
   harmless: the Odoo image has no `en_US.UTF-8` locale. If it stops with
   `out of shared memory`, do what step 3 of `restore.txt` says: when the
   room was too small at the backup, it gives the `max_locks_per_transaction`
   to set on the DB server (the App is already stopped). Then run steps 2 and
   3 again.
4. Put the attachments back. This also ends every sign-in: all users must
   sign in again. It shows only the Docker lines.
5. Copy `deployment-identity` and `app.env` from the backup folder back into
   the directory. Then go to the old `scripts` folder of the release that ran
   before (for v1.2.1, for example `../../setup-v1.2.1/scripts`) and deploy
   that release, without `--upgrade`:

   ```bash
   sudo bash deploy-app.sh --dir /opt/perodua-app
   ```

   It shows `Deployment verified:` with the old release.

The App is down from step 1 to the end of step 5: about one minute for a
database of 112 MB, when the images of the old release are still on the server
(on the sandbox, from v1.2.0 back to v1.0.8: 50 seconds for the commands, 45
seconds without the App).
The time grows with the size of the database (step 3) and of the attachments
(step 4); `restore.txt` gives both sizes before the backup. Step 5 takes
longer when it must pull the images. Meanwhile the HTTPS names show an error
such as `502 Bad Gateway`.

The HTTPS configuration of step 10 can stay: v1.2.1 works with it, and no
nginx step is needed. nginx keeps closing port 443 for a host name that is not
in the table and for the server's IP address, as after step 10. With v1.2.1
the module names use the one-time ticket again, and WOM and TMS cannot sign in
through stgiss. When the cause is solved, do step 11 again from the folder of
v1.2.2.

### From an earlier release

v1.2.2 upgrades the modules only in a directory that runs v1.2.1. A server on
an earlier release first moves to v1.2.1, with the `scripts` folder of kit
commit `07af48b` (it pins v1.2.1). Get that folder, next to the old `setup`
folder:

```bash
curl -fL https://api.github.com/repos/jhchong0405/perodua-server-dependencies/tarball/07af48b442ad5abea5b2c011aa47481c9fa3854b -o setup-v1.2.1.tar.gz
mkdir setup-v1.2.1
tar -xzf setup-v1.2.1.tar.gz -C setup-v1.2.1 --strip-components=1
```

With git: `git clone https://github.com/jhchong0405/perodua-server-dependencies.git perodua-v1.2.1`,
then `git -C perodua-v1.2.1 checkout 07af48b442ad5abea5b2c011aa47481c9fa3854b`.

- **v1.0.5 to v1.0.8:** follow "Upgrade an App server to v1.2.1" in the
  `README.md` of that folder (`setup-v1.2.1/README.md`), without its steps 2
  to 4: they download the newest release, which is now v1.2.2. Its step 6
  must show `RELEASE=client-stable-uiux-v1.2.1`.
- **v1.0.3 or v1.0.4:** first move to v1.0.8: follow "From v1.0.3 or v1.0.4"
  in `setup-v1.2.1/README.md`. Then do the step for v1.0.5 to v1.0.8 above.
- **v1.2.0:** no upgrade path. The scripts of v1.2.1 and v1.2.2 refuse it.

When v1.2.1 runs and is accepted, do the steps above for v1.2.2.

## Uninstall

Uninstall removes the setup from the servers. To start over with an empty
system, a [reset](#stop-start-and-reset) is enough.

Uninstall the App first; the DB server refuses while the App is still connected.

On the App server:

```bash
sudo bash uninstall.sh --role app
```

It removes the containers, their anonymous Docker volumes and `/opt/perodua-app`.
The attachments volume and the images stay unless you add `--purge`. Deploying
the App again uses the kept volume with the same database; for a new empty
database, `deploy-app.sh` asks before deleting the old files in it.

Afterwards, and also when there is no `/opt/perodua-app`, it lists the other
containers with "perodua" in their name or image. An example is the App that the
earlier perodua-odoo package deployed (Compose project `perodua-odoo`). It
deletes each project only after you answer `y`, then asks separately about the
volumes those containers used. The images stay.

On the DB server:

```bash
sudo bash uninstall.sh --role db
```

It removes the database, its login role (and so its password), its access rules,
the listen address it added, its records and a guided `deploy.conf`. PostgreSQL
stays installed; `--purge` also uninstalls it and deletes every database on the
server. Both commands list what they will remove and ask you to type the
database or project name first.

## ISS-Oracle API

The ISS-Oracle API answers read-only queries on the Perodua Oracle EBS database
over HTTP and logs every request in the database. `iss-api.sh` runs the pinned
image `perodua-deploy.novutal.com/iss-oracle-api:v1.0.0` with Docker Compose on
an Ubuntu 24.04 server that can reach the database, for example the App server.
The server needs no Oracle client.

Before the first run:

- This server reaches the database port: `timeout 5 bash -c '</dev/tcp/DB_HOST/1521' && echo reachable`
  prints `reachable`. If not, open the firewall between them.
- The DBA has created [the request log table](#request-log-table-for-the-dba), and the
  database user can read the EBS views and tables the API serves.
- Docker is installed: `sudo bash install-dependencies.sh --role app`, then
  `sudo systemctl enable --now docker`.

```bash
sudo bash iss-api.sh install
```

It asks for the database server, port (1521), service name, user and password,
then who may call the API:

- **Only this server** (the default): for a reverse proxy such as [https.sh](#https), or an SSH tunnel, on this server.
- **Every computer that can reach the server.** Put your cloud provider's firewall
  (security group) in front first: ufw does not filter ports that Docker publishes.

When asked, enter the registry username and password for `perodua-deploy.novutal.com`;
the login is not kept on the server. Wait for `Deployment verified`: from the
container, the database was reachable, the request log was written and a request
without the key was refused; when the install issued a new key, a query with it
was answered too (`check --key` tests a query with a key you already have). The
script prints a new **API key once**. Give it to the calling system's backend,
which sends it in the `X-API-Key` header.

The answers are saved in `/opt/perodua-iss-api/iss-api.env` and the password in
`/opt/perodua-iss-api/secrets/db_password`, which only root can read on the host
and which never appears in `docker inspect`. The first install needs a new or
empty directory; a second deployment on one server needs its own `--dir` and
`PROJECT_NAME`. Running `install` again reuses the settings and asks nothing; to
change a setting, edit `iss-api.env` and run `install` again. To change the
database password, add `DB_PASSWORD_FILE=/root/db-password` (a file that holds
only the new password) to `iss-api.env` and run `install`: the container is
recreated with it. If the result does not become healthy, the last release that
did runs again with its settings and password, and the settings that failed are
kept in `iss-api.env.failed`. For an unattended install, pass the keys of
[iss-api.env.example](scripts/iss-api.env.example) with `--config` and add
`--non-interactive`; without `API_KEY_HASH` there, the deployed key stays.

| Command | What it does |
| --- | --- |
| `sudo bash iss-api.sh status` | State, image, listen address and database |
| `sudo bash iss-api.sh check` | The deployment check again; `--key` also tests a query with a key you enter |
| `sudo bash iss-api.sh logs` | The service log; `--follow` keeps reading |
| `sudo bash iss-api.sh stop` / `start` / `restart` | A stopped API stays stopped after a reboot until `start` |
| `sudo bash iss-api.sh gen-key` | Issues a new API key for the release that runs; the old one stops working at once. It refuses while `iss-api.env` holds changes that `install` has not applied |
| `sudo bash iss-api.sh uninstall` | After you type the project name, removes the container and the files `install` created in `/opt/perodua-iss-api`; `--purge` also removes the image |

A later version of this repository pins a later image: running its `install`
upgrades, and if the new image does not become healthy the last release that did
runs again.

| Symptom | Cause |
| --- | --- |
| `FAIL database ... is not reachable from the container` | No network path to the database port: firewall, VPN, or a wrong `DB_HOST` / `DB_PORT` |
| `FAIL GET / -> 500` | The API cannot sign in (`ORA-01017`), or the request log table or a grant is missing (`ORA-00942`). The error is in `sudo bash iss-api.sh logs` |
| A query with a key gets 401 | Wrong key. Issue a new one with `gen-key` |

### Publish it with HTTPS

1. Install with the default **Only this server**: the API listens on
   `127.0.0.1:8000`, and only nginx on this server reaches it.
2. Add the route of the API to the table of [https.sh](#https),
   `/etc/perodua-https/routes.conf`. On the grey DEV server, where the
   customer's WAF connects to port 80:

   ```
   stgiss.perodua.com.my           /api/       8000   strip,http,api
   ```

   On a server without such a front, use `strip,api`. `strip` sends `/api/x` to
   the API as `/x`; `api` closes the documentation pages and limits the requests
   (see [An API route](#an-api-route)). First remove every nginx file that was
   written by hand for the API, such as one with its own default server for
   port 443 or its own rate limit: `apply` refuses the first, and the second
   adds a second limit.
3. Write the nginx configuration and check it:

   ```bash
   sudo bash https.sh apply
   sudo bash https.sh status
   ```

The calling systems then use `https://stgiss.perodua.com.my/api/...`:

- Use the exact paths. The seven `/accounting/...` list routes end with `/`, the
  other routes do not. With a wrong `/`, the API redirects to an address outside
  `/api/`, where this server answers 404.
- Do not follow redirects.
- Send the key in the `X-API-Key` header.

Behind the WAF, the request log records the WAF's address as `CLIENT_IP`, not
the address of the calling system.

### Request log table for the DBA

Every request, including one without a key, writes a row. Create the table in
the API user's schema (Oracle 12c or later) and delete old rows on a schedule:

```sql
CREATE TABLE API_REQUEST_LOG (
  LOG_ID          NUMBER GENERATED BY DEFAULT ON NULL AS IDENTITY PRIMARY KEY,
  REQUEST_DATE    DATE NOT NULL,
  REQUEST_METHOD  VARCHAR2(10),
  API_MODULE      VARCHAR2(100),
  API_URL         VARCHAR2(1000),
  CLIENT_IP       VARCHAR2(64),
  API_KEY_HASH    VARCHAR2(64),
  QUERY_STRING    VARCHAR2(4000),
  RESPONSE_STATUS NUMBER(3),
  EXECUTION_TIME  NUMBER(10),
  USER_AGENT      VARCHAR2(1000),
  REQUEST_BODY    VARCHAR2(4000),
  ERROR_MESSAGE   VARCHAR2(4000)
);
CREATE INDEX API_REQUEST_LOG_DATE_IX ON API_REQUEST_LOG (REQUEST_DATE);
-- for example daily: DELETE FROM API_REQUEST_LOG WHERE REQUEST_DATE < SYSDATE - 90;
```

The API queries the EBS objects by their plain names, so the user needs a
synonym and `SELECT` (`EXECUTE` for functions) for each of them.

## RP adapter

The RP adapter is the RP integration gateway's command line. It reads the Oracle
EBS database directly and read-only: a health check for monitoring, a survey of
every object the RP integrations use (columns, Oracle types, row counts, sample
rows) and exports of whole datasets. It can also check the ISS-Oracle API.
`rp-adapter.sh` runs the pinned image `perodua-deploy.novutal.com/rp-adapter:v0.1.0`,
one short-lived container per command, on an Ubuntu 24.04 server that can reach
the database, for example the App server. Nothing keeps running and the server
needs no Oracle client. The adapter runs only its own reviewed queries, each in a
read-only transaction; it never runs SQL typed at run time.

Before the first run:

- This server reaches the database port: `timeout 5 bash -c '</dev/tcp/DB_HOST/1521' && echo reachable`
  prints `reachable`.
- A database account for the adapter. **One with `SELECT` grants only is
  safest**: read-only transactions refuse writes, but a PL/SQL function with its
  own (autonomous) transaction could still write with a more powerful account.
  It needs a synonym and `SELECT` (`EXECUTE` for `GEN_GET_PART_MODEL`) for the
  objects in `sudo bash rp-adapter.sh run db datasets`, like the API's user.
- Docker is installed: `sudo bash install-dependencies.sh --role app`, then
  `sudo systemctl enable --now docker`.

```bash
sudo bash rp-adapter.sh install
```

It asks for the database server, port (1521), service name, user and password,
and, optionally, the ISS-Oracle API's address and key (when [iss-api.sh](#iss-oracle-api)
runs on this server: `http://127.0.0.1:8000`). When asked, enter the registry
username and password for `perodua-deploy.novutal.com`; the login is not kept on
the server. It ends with the database health check from the container; wait for
`Set up and verified`. A `1` in that check (some objects or datasets failed) is
usually a missing grant: the setup is kept, fix the grant and run `health`.

The answers are saved in `/opt/perodua-rp-adapter/rp-adapter.env`, the password
(and API key) in `/opt/perodua-rp-adapter/secrets/`, which only root can read on
the host; they reach the container as mounted files, never as arguments or
environment variables. Results go to `/opt/perodua-rp-adapter/output/`, readable
only by root. To change a setting, edit `rp-adapter.env` and run `install` again;
to change the password, add `DB_PASSWORD_FILE=/root/new-password` (a file that
holds only the password) to `rp-adapter.env` and run `install`: the password is
stored and the line removed. For an unattended install, pass the keys of
[rp-adapter.env.example](scripts/rp-adapter.env.example) with `--config` and add
`--non-interactive`.

| Command | What it does |
| --- | --- |
| `sudo bash rp-adapter.sh health` | Database health check: connection, sign-in, every object and dataset. `--deep` reads one row of each dataset; `--json` for tools |
| `sudo bash rp-adapter.sh survey` | The first look at the database: a report folder under `output/survey/` (`survey.md` to read, `survey.json` for tools, sample CSVs). `--exact` also counts every row (slow on large views); `--rows N` sample size |
| `sudo bash rp-adapter.sh export --all` | Every dataset to CSV (`--format jsonl` for JSON Lines) under `output/export/`, with `manifest.json` (row counts, sha256, column types). Name datasets instead of `--all` for fewer; `--max-rows N` to cap each |
| `sudo bash rp-adapter.sh api-health` | The ISS-Oracle API's health check (when set up with its address and key) |
| `sudo bash rp-adapter.sh run ...` | Any other adapter command: `run db datasets`, `run db objects`, `run db columns ISS_CUSTOMERS_V`, `run db size --exact`, `run db sample customers --rows 5` |
| `sudo bash rp-adapter.sh status` | Settings (no secrets), image, latest survey and export |
| `sudo bash rp-adapter.sh uninstall` | After you type the directory, removes the settings and secrets; the results stay unless `--purge`, which also removes the image |

A later version of this repository pins a later image; its commands pull it on
first use.

### Scripts and monitoring

`health`, `survey`, `export`, `api-health` and `run` return the adapter's exit
code, and with `--json` the adapter prints one JSON document on stdout (messages
go to stderr). `install` returns 0 once the setup is in place (its database
check was OK or WARNING, as it prints) and 3 when it is not. Errors of the script
itself print no JSON:

| Exit code | `health` | `survey`, `export`, `run` |
| --- | --- | --- |
| 0 | OK | done |
| 1 | WARNING: the database answers, some object or dataset failed | done, some parts failed |
| 2 | CRITICAL: not reachable, sign-in refused | nothing usable |
| 3 | UNKNOWN: settings or usage, no setup, or another install/uninstall running | the same |

Other codes come from Docker itself (125 to 127: the container could not start).
Keep stdout and stderr apart when a tool reads the JSON: a first run may print
pull progress on stderr.

A health check every 15 minutes, logging problems to the system journal
(`/etc/cron.d/rp-adapter-health`):

```bash
*/15 * * * * root bash /root/perodua-server-dependencies/scripts/rp-adapter.sh health --json > /var/log/rp-adapter-health.json 2>> /var/log/rp-adapter-health.err || logger -t rp-adapter "health exit $?"
```

A nightly export for another job to pick up (`/etc/cron.d/rp-adapter-export`):

```bash
30 2 * * * root bash /root/perodua-server-dependencies/scripts/rp-adapter.sh export --all --format jsonl >> /var/log/rp-adapter-export.log 2>&1
```

Health checks and exports may run at the same time; while `install` or
`uninstall` changes the setup, other commands stop at once with exit 3.

Each survey or export writes a new folder, named by UTC time, under
`output/survey/` or `output/export/`. The command prints the folder with the
results (`Results on this server: ...`) and `status` shows the latest; the
`manifest.json` there lists the files. Old folders are not deleted
automatically. A `--json` health result carries `overall`, `exit_code` and one
entry per check (`name`, `group`, `status`, `detail`).

If an install is stopped while it replaces the settings (a reboot, `kill -9`),
the other commands refuse to run with exit 3 until you run `install` again; it
first puts the previous settings and secrets back.

| Symptom | Cause |
| --- | --- |
| `login ... ORA-01017` | Wrong user or password: `install --config` with a new `DB_PASSWORD_FILE` |
| `tcp ... not reachable` | No network path to the database port: firewall, VPN, or a wrong `DB_HOST` / `DB_PORT` |
| An object `is not visible to this account` | The user lacks the synonym or the `SELECT` grant on it |
| `Oracle call timed out` | A query ran longer than `CALL_TIMEOUT` seconds (`rp-adapter.env`); raise it for `--exact` on large views |

## RP service

`rp-service.sh` runs the read-only RP pages beside the App, with their own
database, a refresh each night and the sign-in of the hub. `--project
perodua-rp-uat` runs a second service for the App of `/uat`. The steps are in
[docs/rp-service.md](docs/rp-service.md).

## Oracle Field Browser

The Oracle Field Browser is a web tool for the integration work. It shows the
Oracle EBS objects, the RP database (`perodua_oracle2` on the DB server, the
database of the grey App: owner decision of 2026-11-07) and the RP-to-Oracle
mapping, and it has a SQL console. `oracle-view.sh` runs the pinned
image `perodua-deploy.novutal.com/oracle-view:grey-v1.0.220` with Docker Compose on
the App server, and on the DB server it makes the role that the tool signs in
with. The tool is at `https://stgiss.perodua.com.my/dev/oracle-view/` through a
route of [https.sh](#https). Every page and every API call needs a login.

| Part | Where |
| --- | --- |
| Container `oracle-view` on `127.0.0.1:8797` only, run from `/opt/perodua-oracle-view` | App server |
| Route `stgiss.perodua.com.my /dev/oracle-view/ 8797 strip,http` | App server, `/etc/perodua-https/routes.conf` |
| Role `oracle_view_rp` on the database `perodua_oracle2`: read and write on the tables, read-only by default, every right of the owner of the database (DDL, `TRUNCATE`, `CREATE`), and the schema `ovb_stage` for the staging tables of Copy to RP | DB server (PostgreSQL 16) |
| Image `perodua-deploy.novutal.com/oracle-view:grey-v1.0.220`, pulled by digest, or streamed from the Mac ([Install from a streamed image](#install-from-a-streamed-image)) | Private registry |

The Code section of the tool shows the mapping that the RP code writes. The
tool reads it from the RP database: `perodua_master_feed` stores it in the
parameter `perodua_master_feed.mapping_manifest` at each install and upgrade of
the module. The tool reads it at its start and again every 300 s, so a grey roll
changes the Code section with no new release of the tool. While the RP database
has no stored manifest, the tool shows the copy in the image (perodua commit
`e6d8e2fae`, 183 rows) and gives the reason.

The "Open in RP" links of the tool go to the site of the workspace of each
screen, because the sign-in site `https://stgiss.perodua.com.my/dev/app/` lists
no workspace: `https://stgissrp.perodua.com.my/dev/app/` for RESOURCES PLANNING
(MASTER), (FORECAST) and (OPERATION), SYSTEM GENERATION and REPORTING,
`https://stgisscp.perodua.com.my/dev/app/` for CUSTOMER PORTAL and
`https://stgisssp.perodua.com.my/dev/app/` for SUPPLIER PORTAL.

"Import file" in the SQL console (from `grey-v1.0.5`) imports one `.sql` or
`.csv` file of at most 128 MB into an RP target, in Write mode, for the roles
`editor` and `admin`. The import runs in one transaction: when one statement
fails, PostgreSQL rolls back all of it. A rollback does not undo sequence values
(`nextval`, `setval`) and writes outside the transaction (`dblink`, a function
that commits on its own). The import has the rights of the role, so one file can
change or drop every Odoo table. Its temporary files stay under the
`temp_file_limit` of the role (8GB, below); the import shows that limit and warns
when it is `-1` (no limit). The steps and all the limits are in the oracle-view
README, section "Import a file".

`grey-v1.0.6` added the `.xlsx` import (oracle-view PR #29) and the field screens
of RP `46233c9c77de`. `grey-v1.0.7` added the rule "a class without pairs has the
direction none" of the Mapping editor and the mapping file of 2026-11-11 with the
client edits of 2026-11-10 (oracle-view PR #34, #33). `grey-v1.0.8` added the field
screens of RP `6dec5e5d0dc8` (grey v0.67.0, oracle-view PR #35). `grey-v1.0.9` added the
field screens of RP `d162ee0b3a41` (grey v0.68.0, oracle-view PR #37). `grey-v1.0.10` added the
T-SQL dialect of the SQL console, Copy to RP, the stop after a refused Oracle login (oracle-view
PR #39 with #38) and the RP Rows and Filter tabs without the 10,000-row cap (PR #40). `grey-v1.0.11` added the field screens of
RP `87aaf23a4aaa` (grey v0.69.0, oracle-view PR #41). `grey-v1.0.12` added the field screens of RP `702edb39a678`
(grey v0.70.0, oracle-view PR #42). `grey-v1.0.13` added the field screens of RP `e8e417f4acc9` (grey v0.71.0,
oracle-view PR #43). `grey-v1.0.14` showed the rows of a result in the SQL view again when the T-SQL preview is tall
(oracle-view PR #44). `grey-v1.0.15` added the WOM / TMS view (oracle-view PR #46), the closed "Translation" block of
the T-SQL preview (PR #47) and the POST mode of the Mapping view (PR #45). `grey-v1.0.16` gave the Mapping view
two modes, GET and POST, each with the groups Perodua and WOM/TMS, and removed the separate WOM / TMS view
(oracle-view PR #50); it added the reload of the RP table list (PR #48) and the field screens of RP `e19a3d49336e`
(grey v0.72.0, PR #49). It was not installed on grey. `grey-v1.0.17` was the same release with three corrected texts of
the data gap marks (oracle-view PR #51). `grey-v1.0.18` added the field screens of RP `347cd1e3cfe9` (grey v0.73.0,
oracle-view PR #52). `grey-v1.0.19` added the field screens of RP `d3d8cef1bd0a` (grey v0.74.0, oracle-view PR #53).
`grey-v1.0.20` added the field screens of RP `964951397061` (grey v0.75.0, oracle-view PR #54).
`grey-v1.0.21` added the field screens of RP `b230a750d476` (grey v0.76.0, oracle-view PR #55).
`grey-v1.0.22` added the field screens of RP `3e2bf5000af7` (grey v0.77.0, oracle-view PR #56).
`grey-v1.0.23` added the field screens of RP `89500cfb9c52` (grey v0.78.0, oracle-view PR #57).
`grey-v1.0.24` added the POST and GET data of the RP master `17c5e248b0e1` (the ISS price lists, PSS part master, ISS order line
status and PMSB service part IDDI senders; data only, oracle-view main `8a599c7`).
`grey-v1.0.25` showed the POST target columns that the built RP writer does not write as "Not sent", with the reason
from the RP write catalog, and listed the plan pairs on columns that the writer must never send (oracle-view PR #58).
It was not installed on grey. `grey-v1.0.26` added that change, the field screens of RP `ee7128d351e4` (grey v0.79.0,
oracle-view PR #59) and the WOM order data of 2026-11-16 (POST /api/order). `grey-v1.0.27` was built but not pinned:
its image held an old RP scope file. `grey-v1.0.28` added the RP database scope Perodua | All (oracle-view PR #60),
the marks of the settings that are empty on grey in the POST mode (PR #61) and the field screens of RP `3b3c55e18f42`
(grey v0.80.0, PR #62). `grey-v1.0.29` added the field screens of RP `cd392a1c6cae` (grey v0.81.0, oracle-view PR #63).
`grey-v1.0.30` added the field screens of RP `f422aaf5f153` (grey v0.82.0, oracle-view PR #65).
`grey-v1.0.31` added the field screens of RP `672277dbd44c` (grey v0.83.0, oracle-view PR #66).
`grey-v1.0.32` added the field screens of RP `d6319708d6f2` (grey v0.84.0, oracle-view PR #67).
`grey-v1.0.33` added the field screens of RP `a9cee39487b1` (grey v0.85.0, oracle-view PR #68), a listen queue of 128 (PR #64), and `rp_scope.json` from the git commit of the image (PR #69).
`grey-v1.0.34` added the field screens of RP `7885fe803aca` (grey v0.86.0, oracle-view PR #72; no field change), the file preview and Add lines (PR #70), and the tsql-translator 0.2.0 package (PR #71).
`grey-v1.0.35` added the field screens of RP `47688def463e` (grey v0.87.0, oracle-view PR #73; no field change: the new perodua_wom_post fields show on no RP screen).
`grey-v1.0.36` added the field screens of RP `34629c602a7e` (grey v0.88.0, oracle-view PR #74: 2,408 fields, 197 screens, the new page Forecast Adjustment / Approval) and the POST data with WOM-ORDER and WOM-ROUTE as built and switched off.
`grey-v1.0.37` added the field screens of RP `47ae76aa4819` (grey v0.90.0, oracle-view PR #75 and PR #76; no field change) and the POST data of RP PRs #2678, #2680 and #2681: EBS-1, PSS-11, PWS-1 and EPAC-1 live, PSS-12 built and switched off.
`grey-v1.0.38` added the field screens of RP `71096cfa6fcb` (grey v0.91.0, oracle-view PR #77; no field change) and the POST data of RP PRs #2676 and #2684 (WOM-ORDER and WOM-ROUTE, still switched off).
`grey-v1.0.39` added the field screens of RP `773e4fb8de1c` (grey v0.92.0, oracle-view PR #78: the Product Sub Category approval fields; 2,416 fields).
`grey-v1.0.40` added the field screens of RP `23a0da16ce6e` (grey v0.93.0, oracle-view PR #79; no field change) and the GET and POST data of 2026-11-19: a new grey feed state read (the flex feeds loaded by hand), the GET feed facts at RP `23a0da16c` (EBS-23 ready) and the PSS-11 exact PART_NO match (RP #2683).
`grey-v1.0.41` added the field screens of RP `59bcbc648818` (grey v0.94.0, roll 1142 at `7737859e53bd`, product code equal; oracle-view PR #80; no field change) and the POST data of roll 1142: W4 price list PART_CATEGORY_ID (C8), the WOM inbound send (#2698, off), the W8 PART_NO match rule on adapter 0.16.0 (#2704) and the E01 ECC PO line price (#2691).
`grey-v1.0.42` added the field screens of RP `7197e8524946` (grey v0.95.0, roll 1143; oracle-view PR #82; no field change) and the POST data of roll 1143: the ISS price list job every minute (W15 #2703) and the grey adapter 0.20.0 (PSS-11 and PSS-12 adapter need met, empty PART_CATEGORY_ID sent, EBS-23 served); the first image whose field_screens.json comes from HEAD (oracle-view PR #81).
`grey-v1.0.43` added the field screens of RP `865f2e507bf2` (grey v0.97.0, rolls 1144 and 1145; oracle-view PRs #83 and #84: Direct Item PO Generation back with 3 columns, 2,419 fields), the label meanings of the GET and POST pages (#85, #87), the GET live rule of #88, and the POST and GET data of rolls 1144 and 1145 with the switch-ons of 2026-11-20 (adapter 0.24.0; 8 master feeds and the PSS line status live; WOM switched on).
`grey-v1.0.44` added the POST data of the first PROMISE write: PROMISE-5 (the PMSB service parts IDDI job) is live after its first batch to ENTPP2 at 2026-11-20 06:28:46Z UTC with read-back success (grey read 06:58:30Z UTC); the code, the field screens and the GET data are those of `grey-v1.0.43`.
`grey-v1.0.45` added the field screens of RP `43d6f69fa30b` (grey v0.98.0, roll 1146; oracle-view PR #89: the Supplier Code and Customer Code list columns and the Is Intercompany tick of Supplier Profile, 2,420 fields); the code and the POST and GET data are those of `grey-v1.0.44`.
`grey-v1.0.46` added the field screens of RP `ce2bcfa0b128` (grey v0.99.0, roll 1147; oracle-view PR #90; no field change) and the POST and GET data of roll 1147: the WOM rows say that WOM is on by default since PR #2753 (they stay ready), the code cites follow `ce2bcfa0b`, and the PROMISE-5 and PSS line status counts of the grey read of 2026-11-20 14:19 UTC.
`grey-v1.0.47` added the GET group "WOM/TMS: POST into RP" for the interfaces that WOM or TMS POSTs into RP (oracle-view PR #92, owner order 2026-11-21), the field screens of RP `8310097c49f4` (grey v0.101.0, rolls 1148 and 1149; PRs #91 and #93; no field change) and the POST and GET data of rolls 1148 and 1149: the WOM partner, part category, part and order cancel senders of RP #2759 (ready, 0 sends) and the master feed defaults of RP #2755.
`grey-v1.0.48` added the field screens of RP `2e149cf1acb5` (grey v0.102.0, roll 1150; oracle-view PR #94; 2451 fields on 200 screens, before 2420 on 197) and the POST and GET data of roll 1150: batch 1120 and the 1119 Land b rows say "on grey since roll 1150", ISS-PO-AGENTS is live, EBS-20 is ready, the adapter texts read 0.29.0, and 9 WOM partner, part category and part gap items.
`grey-v1.0.49` added the field screens of RP `a6c4349fb258` (grey v0.103.0, roll 1151; oracle-view PR #95; no field change) and the POST and GET data of RP #2752 and roll 1151: the IDDI, EBS PO and ISS order line status jobs on by default, ACCRUAL_ACCOUNT_ID by the Part Type, the adapter 0.30.0 default targets and reserve, the grey PO settings set, and the WOM status route of RP #2795 open for the gateway account (the rows stay ready).
`grey-v1.0.50` added the POST group "WOM/TMS: GET from RP", a mark of who builds each API and a mark of whether a gap was asked (oracle-view PR #96, owner question 2026-11-23), the field screens of RP `438090b9f9a0` (grey v0.104.0, roll 1152; PR #97; no field change) and the POST and GET data of RP #2808 (H02): the WOM partner, product and order jobs ready in the RP registry with their open items, and the RP page Interface Jobs.
`grey-v1.0.51` added the field screens of RP `45f8fb27e90e` (grey v0.106.0, rolls 1153 and 1154; oracle-view PR #99; 2462 fields on 201 screens, before 2451 on 200: the Port page, the payment slip number, the sales order who columns and the export tabs), the D13 override text (PR #98) and the POST and GET data of RP #2819 and #2818: the EBS natural account feed live, the price list reader, and the WOM NCR, stock adjustment and inventory receivers ready (the transporter invoice not required by the client).
`grey-v1.0.52` added the field screens of RP `5af7fc560d60` (grey v0.107.0, roll 1155; oracle-view PR #100; 2477 fields, before 2462: the WOM fields of RP #2824 on the job order, product, part category, customer and supplier pages) and the POST and GET data of RP #2824 and #2825: the RP pages with Send to WOM in the WOM triggers, and the WOM Main Category on the RP Parts Categories page.`grey-v1.0.53` adds the field screens of RP `f0b49a61c706` (grey v0.109.0, rolls 1156 and 1157; oracle-view PRs #101 and #102; 2498 fields on 204 screens, before 2477 on 201: the SPN ECI Documents page, the Overseas Operation Data tab, the IDDI Supplier Code, the Import Documentation Document Checklist, the retail price rule amounts and Cost Price, the customer export payment term, and the row controls of line tables) and the POST and GET data of rolls 1156 and 1157: the WOM job order send live, the one-price check of Publish Pricing on PWS-1 and EPAC-1, and the Picking and Packing steps in the WOM Status O texts.
`grey-v1.0.54` added the field screens of RP `7722dab1b1f1` (grey v0.110.0, roll 1158; oracle-view PR #103; the Port Of Loading screen and the export cargo pick-up conditions of the 5 Inco terms) and the POST and GET data of rolls 1158 and 1159 (RP `6161571261c8`, grey v0.111.0): the own WOM receiver routes of order status, NCR, stock adjustment and inventory beside the batch route, and the WOM send and status reads.
`grey-v1.0.55` added the POST and GET data of RP `cea99a931e5f` (grey v0.112.0, roll 1160; the field screens of RP `7722dab1b1f1` stay): the one result object, the request read route and the 401 and 405 answers of the own WOM receiver routes, and the EBS PO for Manual IDDI live (Manual PO batches read back with success).
`grey-v1.0.56` added the field screens of RP `0085b9c93586` (grey v0.113.0, roll 1161; oracle-view PR #104; the EDIE part of the Manual PO page, 2502 fields) and its POST and GET data: the new row PO to EDIE (target EDI.EDI_POS, ready), the EDIE order number as the EBS PO DOCUMENT_NUM of a DMC import PO, the gateway round 2 (UUID Idempotency-Key, four-key answer) and the grey adapter 0.31.0.
`grey-v1.0.57` added the field screens of RP `dd331281658d` (grey v0.114.0, roll 1162; oracle-view PR #105; batch 1123 Land D: the Flight / Sea Schedule screen on its own model, the Campaign Discount (%) column and the Customer Delivery Location screen, 2511 fields on 205 screens) and the POST and GET data of RP `aebab133d0e3` (grey v0.115.0, roll 1163): the WOM receiver routes of the gateway build 2 (stock-adjustment path, batch routes closed at the web tier, 401, 429, 409 and 422 answers).
`grey-v1.0.58` added the field screens of RP `5c758fa0e215` (grey v0.121.0, rolls 1164 to 1169; oracle-view PR #106: the IDDI Generate Import Order screen, Stock Balance, Customer Reference, Supplier Invoice, Flight / Sea Schedule and the ECC PO EBS error, 2521 fields on 206 screens) and the POST and GET data of RP `db92510fb991` (grey v0.122.0, roll 1170): the AP supplier and transporter invoice rows to EBS (ready, INVOICE_ID from the EBS sequence), the EBS PO for every Order Source with the lubricant PO row live, the WOM status letters P, K, O, F, D and R, and the grey adapter 0.33.0.
`grey-v1.0.59` added the field screens of RP `7340c3b2217e` (grey v0.126.0, rolls 1173 and 1174; oracle-view PRs #107 and #108: Stock Balance on the two Warehouse Parts lists, 2522 fields on 206 screens) and the POST and GET data of the same RP: the 2-way EBS PO line flags, the AP review r4 rules, the WOM API v3 answers with their Retry-After values, the ISS line status steps of a job order with no stock and the grey adapter 0.36.1.
`grey-v1.0.60` added the POST and GET data of RP `c3c961ad2809` (grey v0.127.0, roll 1175): the AR customer invoice row to EBS (ready, targets RA_INTERFACE_LINES_ALL and RA_INTERFACE_DISTRIBUTIONS_ALL), the AP review r5 rules, the first written AP batch, the general ledger account feed state and the grey adapter 0.37.2; the field screens stay those of RP `7340c3b2217e`.
`grey-v1.0.61` added the field screens of RP `2dd218cf6058` (grey v0.129.0, rolls 1175 and 1176; oracle-view PR #109: the Rules Setup screen with Product Code and the labels Part Type and Product Code, and the Retail Price List screens with the label Retail Price and no Price Discount column, 2515 fields on 206 screens).
`grey-v1.0.62` added the field screens of RP `74537baae938` (grey v0.130.0, roll 1177; oracle-view PR #110: GL Accrual State and Reason on the ECC PO screens, 2517 fields on 206 screens, and a safer label rule) and the POST and GET data of the same RP: the GL receiving accrual row (ready, target GL_INTERFACE), the PO line RECEIVING_ROUTING_ID, the AR review r5 and AP review r6 rules, the WOM import job orders and the grey adapter 0.38.1.
`grey-v1.0.63` added the Guide button (oracle-view PR #111): a guide for each page for beginners, front end only, with the same field screens and data as `grey-v1.0.62`.
`grey-v1.0.64` added the field screens of RP `2e9623eaa2ad` (grey v0.131.0, roll 1178; oracle-view PR #112: the part form Franchise Code, EOP and EOL, the SPN Check Result columns and the SPN supplier review, the BOM List columns, MVP Plans, Accounting Rules Setup and the customer Export Order, 2530 fields on 208 screens, page dump format 3) and the POST and GET data of the same RP: the WOM order soNo empty in each cargo, the WOM status refusal answer, EDIE-PO with PR #2875 merged, and the cites of merged work at their merge commits.
`grey-v1.0.65` added the field screens of RP `f97db050387f` (grey v0.132.0, roll 1179; oracle-view PR #113: the new Purchase Order page under Manual PO, Container Type Size on the Import Documentation, the SPN BOM List notice, the parts of the MVP Generate IDDI wizard and no IDDI part column, 2545 fields on 209 screens), with the same POST and GET data as `grey-v1.0.64`.
`grey-v1.0.66` added the POST and GET data of RP `a2fe4cbdf2fc` (grey v0.133.0, roll 1180, RP PR #2956): the WOM import job order values typeSize, customerRef and vesselSchedule from the Import Documentation, the container and seal source, and the K1 Submitted send of Order Creation, with the same field screens as `grey-v1.0.65`.
`grey-v1.0.67` added the field screens of RP `ff524ff90a6e` (grey v0.135.0, roll 1182; oracle-view PR #114: the file cell of a new Proforma payment slip and of a new export payment) and the POST and GET data of the same RP after a state audit of every row: the PO header INTERFACE_SOURCE_CODE ISS and adapter 0.38.2 (roll 1181), EBS-10 not built, the TMS rows that Asolute did not give removed by the owner decision, and the reads of 2026-11-26.
`grey-v1.0.68` (built, never installed: the owner put the API rows first) added the field screens of RP `c4310b3669c1` (grey roll 1183; oracle-view PR #115: IDDI at Confirm on Order Types and the new Local Invoices page, 2546 fields on 211 screens; rolls 1184 and 1185 changed no page), the mapping manifest of RP `b6b89071e46c` (grey v0.139.0, roll 1185) and five new viewer accounts, with the same POST and GET data as `grey-v1.0.67`.
`grey-v1.0.69` added the POST and GET data of RP `b6b89071e46c` (grey rolls 1183 to 1185: AR every 5 minutes and only for customer codes 1 and 2, GL accounts from Accounting Rules Setup, the GL cost journal (EBS-4 and EBS-5 ready), PSS ETA BO (PSS-14 ready) and adapter 0.39.0), on top of `grey-v1.0.68`.
`grey-v1.0.70` added the field screens of RP `d94ce270e7b0` (grey rolls 1186 and 1187; oracle-view PR #116: the Packing tab of the Proforma Invoice, WOM Cancel State and Text of the Job Order (Inbound), the new GL Cycles page, 2592 fields on 212 screens) and the POST and GET data of the same RP (the WOM inbound cancel, the GL accrual dates, the GL cost floor and the GL Cycles page in the texts).`grey-v1.0.71` added the POST and GET data of RP `d208e55c9155` (grey roll 1189: WOM status letters C, S and U, the WOM units of a stock adjustment line, the NCR to SMQR ticket, the source order number and PSS Confirmed Date of pulled orders, the GL receiving accrual floor; EBS-20 and ISS-PO-AGENTS live), on top of `grey-v1.0.70`; its field screens are those of `grey-v1.0.70`.
`grey-v1.0.72` added the field screens of RP `0e45f98f9833` (grey rolls 1188 to 1190; oracle-view PR #117: PSS Confirmed Date on the Sales Order screens, the Based UOM, Conversion and Package UOM columns of the stock adjustment lines, 2596 fields on 212 screens) and removed the notes of the POST list status of 2026-11-10 ("its switches were off") from 18 interfaces; no state changes.
`grey-v1.0.73` added the field screens of RP `69f4ebd451ad` (grey rolls 1191 and 1192; oracle-view PR #118: Order Package UOM, Conversion and Basic UOM on the Commercial Invoice lines, the new Upload Parts wizard, the New form of Customer SMQR; 2604 fields on 214 screens), on top of `grey-v1.0.72`; its POST and GET data were those of `grey-v1.0.72`.
`grey-v1.0.74` added the POST and GET data of RP `e656e3d1f374` (grey roll 1199): owner decisions of 2026-11-27 (PSS-10 live by stage 1, stage 2 is the client program; POWER-3 and PETRONAS-LUB-3 not required), the PSOS-2 to PSOS-6 texts from the client file, WOM-PARTNER live, PSS-3 ready (job on, adapter 0.40.0, no batch yet), and the mapping manifest of grey RP `8265b2e0aac5`; its field screens were those of `grey-v1.0.73`.
`grey-v1.0.75` added the POST and GET data of RP `8265b2e0aac5` (grey rolls 1200 and 1201): the GL cost from Stock Movement (EBS-4, EBS-5), PSOS-2 live, PSOS-3, PSOS-4 and PSS-4 ready (jobs on, no batch yet), adapter 0.43.0 with 16 granted tables; on top of `grey-v1.0.74`; its field screens were those of `grey-v1.0.73`.
`grey-v1.0.76` added the POST and GET data of RP `047910c46606` (grey roll 1204): POWER-1 ready (built, adapter 0.44.0, waits for the POWER database setting), EBS-14 not built (no code writes LUB_PO_NO), the new row PPS-PRICE-LIST (not built), the WOM export job order E, the B1 rule of the ISS order line status and the H15 Order Source rule; the field screens of RP `13dd9a4c444d` (oracle-view PR #119, no data change) and the mapping manifest of grey RP `0d100e82a3c4`.
`grey-v1.0.77` added the POST and GET data of RP `0d100e82a3c4` (grey rolls 1205 and 1206): EBS-7 ready (the GL adjustment cycle), the PSOS date floors, the event sends of 18 jobs, the EBS unit names of the part units, adapter 0.45.1, and the held PSS-14 batch; the mapping manifest of grey RP `52f4cd5fb322`; its field screens are those of `grey-v1.0.76`.
`grey-v1.0.78` added the POST and GET data of RP `52f4cd5fb322` (grey rolls 1207 and 1208): adapter 0.48.0, PSS-12 built and on (ready, no done batch yet), the PO unit wait UNIT_NOT_EBS, the POWER-1 review fixes, the B1 return fix and the H20 draft invoices of the WOM and TMS status receivers; its field screens and mapping manifest are those of `grey-v1.0.77`.
`grey-v1.0.79` added the POST and GET data of RP `301c3e141f45` (grey roll 1209): adapter 0.49.0, PSS-14 live (two done batches; lines of another writer are skipped as OTHER_WRITER), the PSS-12 update of three columns and its start rule, and the POWER-1 hold after a failed send; its field screens are those of `grey-v1.0.78`; the mapping manifest of grey RP `301c3e141f45`.
`grey-v1.0.80` added the field screens of RP `068c275d792e` (grey rolls 1204 to 1210; oracle-view PRs #120 and #121: Stock Adjustment No., Unit Cost, WOM Status, Acknowledged By, 27 external portal pages with no screen) and the POST and GET data of RP `068c275d792e` (roll 1210: the PROMISE-5 supplier Acknowledge; the owner WOM/TMS scope of 2026-11-29: 7 WOM rows not required); the mapping manifest of grey RP `068c275d792e`.
`grey-v1.0.81` added the field screens of RP `1e1cc52f6a3a` (grey roll 1211; oracle-view PR #122: Original Qty and After Adjustment Qty on the stock adjustment screen, Stock Balance by Warehouse on Products, the Import Result of the price list import, no Packing rows on the customer portal door of the proforma invoices; page dump format 4); its POST and GET data are those of `grey-v1.0.80`.
`grey-v1.0.82` added the field screens of RP `c403aa31940d` (grey roll 1212; oracle-view PR #123: the Status filter of Product SPIS, SPPS and its supplier portal door; page dump format 5 with field origins); its POST and GET data are those of `grey-v1.0.80`.
`grey-v1.0.83` added the field screens of RP `49f97b534665` (grey roll 1213; oracle-view PR #124: no place change, 10 external portal pages with no screen) and the POST and GET data of RP `49f97b534665` (grey rolls 1211 to 1213: WOM-CHARGE-MASTER and WOM-USER live, the new GET row EBS-CUSTOMER-RECEIPTS mock, the POWER-1 write attempts, adapter 0.50.0); the mapping manifest of grey RP `49f97b534665`.
`grey-v1.0.84` added the POST and GET data of RP `c9c376ffb702` (grey rolls 1214 and 1215: the WOM charge master and user state rows are on, the read facts after roll 1215); its field screens are those of `grey-v1.0.83` (rolls 1214 and 1215 change no place); the mapping manifest of grey RP `c9c376ffb702`.
`grey-v1.0.86` added the Reports mode of the Mapping view (oracle-view PR #127: the 20 client reports, each item with its RP source, verdict and who must act), the state written of the POST data (PR #125) and the POST and GET data of RP `354800189af6` (grey roll 1216: EBS-4, EBS-6 and EBS-9 written, the read facts after roll 1216); the field screens of RP `354800189af6` (PR #126); the mapping manifest of grey RP `354800189af6`.
`grey-v1.0.87` added the item states of the Reports mode (oracle-view PR #128: live, ready, mock, not_built, not_required as on the GET and POST pages) and the 20 client example report files beside their items (PR #129: files outside git, sha256 manifest); the field screens of RP `c7441790b6a7` (grey roll 1218, PR #130: no place change); the POST and GET data of `grey-v1.0.86`; the mapping manifest of grey RP `98d9e7c5e0ed` (roll 1219).
`grey-v1.0.88` added the POST and GET data of RP `c7441790b6a7` (grey rolls 1217 and 1218: PSS-11 gets the second sender pss_item_packaging_qty, which no RP page can start yet; adapter 0.51.0; the WOM export job order typeSize 20GP; the class read of customer invoices; no state change); its field screens, Reports states and example files are those of `grey-v1.0.87`; the mapping manifest of grey RP `98d9e7c5e0ed` (roll 1219).
`grey-v1.0.89` added the field screens of RP `0936924367c7` (grey rolls 1219 and 1220, oracle-view PR #131: the Stock Adjustment line field Adjustment Type, 2618 fields) and the POST and GET data of RP `0936924367c7` (EDIE-PO written, the WOM stock adjustment line type of #3105, EBS-7 GL by line type); its Reports states and example files are those of `grey-v1.0.88`; the mapping manifest of grey RP `0936924367c7` (roll 1220).
`grey-v1.0.90` added the field screens of RP `3ffe4bd24c52` (grey rolls 1221 to 1223, oracle-view PR #132: Response Entered By, IDDI Order No, the Shipping Instruction of Export Documentation; 2622 fields) and the POST and GET data of RP `3ffe4bd24c52` (EBS-CUSTOMER-RECEIPTS enabled and still mock, the WOM counts, no state change); its Reports states and example files are those of `grey-v1.0.89`; the mapping manifest of grey RP `3ffe4bd24c52` (roll 1223).
`grey-v1.0.91` added the POST and GET data of RP `86912dbae811` (grey roll 1224, URGENT: PSS-2 and PPS-2 write ISS_ORDERS.ORDER_STATUS through the adapter target iss_orders, the ISS feed header columns, adapter 0.53.0) and the Reports states after RP PR #3103 (grey roll 1225: the built class A items, live 60 of 300 items); its field screens are those of `grey-v1.0.90`; the mapping manifest of grey RP `023f7dab79ad` (roll 1225).
`grey-v1.0.92` added the field screens of RP `023f7dab79ad` (grey rolls 1224 and 1225, oracle-view PR #133: the six new REPORTING pages, 2690 fields on 220 screens); its POST and GET data and Reports states are those of `grey-v1.0.91`; the mapping manifest of grey RP `023f7dab79ad` (roll 1225).
`grey-v1.0.93` added the field screens of RP `015d5514725a` (grey roll 1226 = fieldscan Land PR #3135, oracle-view PR #134: WOM NCR No, WOM Adjustment No, WOM Reason; 2693 fields) and the POST and GET data of RP `015d5514725a` (FS02 credit limit lock and GL Start Date mirror, FS03 WOM numbers on the pages, FS08 ETA_DATE source; no state change); its Reports states are those of `grey-v1.0.92`; the mapping manifest of grey RP `015d5514725a` (roll 1226).
`grey-v1.0.94` added the read-only Interface settings mode (oracle-view PR #135, RP FS05 #3115: 99 keys of RP `015d5514725a` with the dated grey observation and the fixed values of 13 jobs; a secret key shows its name and group only); its field screens, POST and GET data and Reports states are those of `grey-v1.0.93`; the mapping manifest of grey RP `8e387c6dcb9c` (roll 1227).
`grey-v1.0.95` added the field screens of RP `f415ca348` (roll 1228, PR #136: 2694 fields, 8999 places; Main (sent to PSS) tick) and POST/GET data step 1228 (52fc7e5b: PSS-11 and PACKAGING_QTY source = main Customer Packaging (#3136); EBS-8 ready; WOM-OUTBOUND-STATUS live).
`grey-v1.0.96` added the POST and GET data of RP `8faa73f21` (grey rolls 1229 and 1230, data steps 1229 and 1230: the ISS order feed reads ISS_FLAG N or Y with ISS_SYNC not Y; PSS-2 and PPS-2 write ISS_SYNC through the adapter target iss_line_sync; the ISS header first-match rule; PSS-11 sets INTEGRATION_FLAG N and sends at the next tick; PSS-12, PSS-14 and POWER-1 send at the next tick; adapter 0.58.0); its field screens stay those of RP `f415ca348`.
`grey-v1.0.97` added the field screens of RP `e6533eeb9afd` (grey roll 1231, oracle-view PR #137: 2723 fields, 9076 places on 223 screens; portal wave 6 Schedule Advices, Attachment 1/2/3, Paid (verified), Kitting Item?, Dangerous Goods?, WOM Status Note) and the POST and GET data of RP `e6533eeb9afd` (data step 1231: EBS-9 approver rule for portal agent bills, WOM-ORDER Proforma gate, WOM status Not Sure note and Status I Tally In, WOM charge master registry LIVE; no state change).
`grey-v1.0.98` added the field screens of RP `2b8c760f7751` (grey roll 1232 = aligned candidate of master and wave M, oracle-view PR #138: 2744 fields, 9168 places on 227 screens; H50 All Invoices and Local Invoices, H57 Export Inco Terms, H49 Customer SMQR form, lane A8 job acceptance fields); its POST and GET data stay those of step 1231 (roll 1232 changes no interface row).
`grey-v1.0.99` added the Mapping view fix of the package quantity (oracle-view PR #139): ENTRP2:DSS.SVC_POS_ITEMS.PACKAGING_QTY pairs with perodua_customer_packaging.quantity_per_package of the main Customer Packaging (both directions, with the main packaging and INTEGRATION_FLAG N rules), and the removed part field Customer Unit Packing has no pair; its field screens, POST and GET data and Reports stay those of v1.0.98.
`grey-v1.0.100` added the WOM master data send of 2026-12-02 (partner, part category and product rows live with their counts), the PROMISE-5 APPROVED note of roll 1235, and the GET mapping of grey RP cc88645bf (roll 1236: ISS go-live order migration of #3185 in master behind a switch).
`grey-v1.0.101` added rolls 1237 and 1238 of 2026-12-02: PSS-3 one content list per invoice (DOCNO the invoice number, BOXNUM the boxes, adapter 0.66.0), EBS item organizations 5 and 13, EBS AR ship-to pair, EBS AP PO status wait, and the GET mapping of grey RP 5432d4a86 (ISS closures and holds).
`grey-v1.0.102` added the client tables ISSINT.ISS_SVCPART_MVP and ISS_SVCPART_MVP_LINES (with the IDDI tables) to the ENTPP2 catalog, and the interface row PROMISE-MVP (not built, build item B-68).
`grey-v1.0.103` added the interface rows of grey rolls 1239-1241 (EBS-9 AP credit memo waits for the guarded first write, EBS-2 job off until B-62, PSS-3 live from the batch read of 2026-12-03 04:55 KL, AP credit field rules).
`grey-v1.0.104` added the interface rows of grey roll 1242 (EBS-2 job on with the discount waits and the list price backfill, PSS-2 and PPS-2 ISS_SYNC retry and hold, PSS-11 INTEGRATION_FLAG rule, EBS-17 discount pairs).
`grey-v1.0.105` added the interface rows of grey roll 1243 (PROMISE-MVP ready with its field map and the job OFF, EBS-2 job on with the discount waits, EBS-9 credit memo switch False, ISS_SYNC busy retry, WOM-PARTNER warehouses).
`grey-v1.0.106` added the interface rows of grey rolls 1244 to 1249 (EBS-2 live with the B-79b type and term rules and the term hold, PSS-4 live with Written invoices and the B-R34 locks, EBS-4/EBS-5 export Transaction and the H45/H55 cost rules, WOM-PRODUCT resend after a change with null putaway levels, WOM-ORDER kitting jobs).
`grey-v1.0.107` added the interface rows of grey roll 1250 r3 (EBS-2, PSS-3 and PSS-4 wake at once on their events with a 5-minute fallback, B-91; PSS-4 kept SCC plans, B-R35; the B-90 ISS go-live price list rule).
`grey-v1.0.108` added the interface rows of grey roll 1251 (WOM-PRODUCT Storage Unit and Pallet Slot after the B-94 data step, EBS-9 AP credit proof from the EBS read-back with adapter 0.90.0, PSS-2/PPS-2 status 41 and the header roll-up of B-95, PSS-3 and EBS-2 wake texts).
`grey-v1.0.109` added the interface rows of grey roll 1252 (PSS-3 PORECID from the client sequence by NEXTVAL with the guarded first send still waiting, EBS-11 ECC PO ATTRIBUTE2 text of B-117).
`grey-v1.0.110` added the interface rows of grey roll 1253 (PSS-3 porecIdSource gate with adapter 0.96.0 and the B-R39 hold, PROMISE-MVP ranges set with the first write waiting, NO_TAX for PSS-4 and POWER-1, publish refusal for PSS-10/PWS-1/EPAC-1/PSOS-6, B-77 PROMISE tab).
`grey-v1.0.111` set PSS-3 back to built and on after the B-93 guarded first send passed (INV/2026/00007, PORECID 9337662 by NEXTVAL, row 136 ON and batch boxes 20 since 10:25:02 KL).
`grey-v1.0.112` added the interface rows of grey roll 1254 (GL journals with GROUP_ID NULL and the RP batch key in REFERENCE6 with adapter 0.97.0, EBS-4 to EBS-7 texts) and sets PSS-3 back to built and on after the B-93 guarded first send passed (PORECID 9337662); grey-v1.0.111 was built but not installed.
`grey-v1.0.113` added the interface rows of grey roll 1255 (B-121 PO unit price above 0 checked at Confirm and Approve for EBS-11 to EBS-13, PSS-3 PORECID lock and cleanup limits of adapter 0.98.0).
`grey-v1.0.114` added the interface rows of grey roll 1256 and sets PROMISE-MVP to live after the B-68 guarded first write (batch 277, MVPD-2026-0014-8886, vendor 8886, 1 header and 1,501 lines in ISSINT.ISS_SVCPART_MVP, 16:53:11 KL); plan 9 waits for a wider header range and a new owner yes.
`grey-v1.0.115` added the interface rows of grey roll 1257: the new row EBS-13-DD (DD_PO_NO, live after the first write of batch 289, PO-HQ-2026-0028), EBS-14 LUB_PO_NO ready and on, the PO step 7 texts of EBS-13, PPS-2 and PSS-2, and the B-125 pay group source of EBS-9 PAY_GROUP_LOOKUP_CODE (adapter 0.101.0).
`grey-v1.0.116` added the interface rows of grey roll 1258: B-129 one EBS PO line per part (EBS-11, EBS-12, EBS-13), the GL REFERENCE6 gate of adapter 0.102.0 (EBS-4 to EBS-8), the B-91 sweep marks (EBS-2, PSS-3), the 41 claim recheck (PSS-2, PPS-2), the AP credit switch on (EBS-9, 19:57 KL) and MVP plan 9 written (PROMISE-MVP, header 800000002).
`grey-v1.0.117` added the interface rows of grey roll 1259: B-135 no guarded first credit write (EBS-9) and B-136 MVP for every supplier with an EBS Vendor Id in parts of 2,000 lines (PROMISE-MVP and the MVP target fields MVP_HEADER_ID, MVP_NO, VENDOR_ID and ITEM_ID).
`grey-v1.0.118` added the interface rows of grey roll 1261: B-97 AR pair sales accounts (EBS-2, mode pairs), B-102 AR DESCRIPTION setting, B-103 GL cost accounts by Order Class (EBS-4, EBS-5), B-113-B6 EBS PO line numbers of EBS-held POs (EBS-9, EBS-11 to EBS-13), and the Land #3251 rows (adapter 0.103.0 REV PERCENT check, SHIP_TO_USES wait, AR type maps, ISS list unit).
`grey-v1.0.119` added the interface rows of grey roll 1262: B-20 USD export AR (adapter 0.104.0 CURRENCY_CODE USD with Corporate, USD in ar_corporate_rate_currencies, EX lines wait AR5), B-98 AR part centre 710001, B-99 intercompany customer entries, B-100 cash customer CASH (EBS-2, AR lines and distributions).
`grey-v1.0.120` added the interface rows of grey roll 1263: B-105 GL cost by customer code (interco, CASH, departments), B-108 JO numbers in REFERENCE10 and Document No, B-107 Direct Delivery receiving accrual, B-109 ECC-ACCRUAL rules without a Part Type and the recoverable-tax setting (off), B-106 RPPC transfer receipt journal (built, waits for the first Send), and the B-64 rows (EBS PO Order Source, import price, POWER Part No., mock notes).
`grey-v1.0.121` added the interface rows of grey roll 1264: B-113U EBS PO shipment 2-way update (new row EBS-9-2WAY, written; new target PO.PO_LINE_LOCATIONS_ALL#; EBS-9 A3 text; adapter 0.105.0 target ebs_po_shipment_match).
`grey-v1.0.122` added the interface rows of grey roll 1265: B-143 EBS PO DOCUMENT_NUM of a DMC import PO = RP PO number (EBS-12, EBS-13, EDIE-PO, targets DOCUMENT_NUM, PO_NUMBER, ORDER_NO) and B-146 no ACKNOWLEDGED update to PROMISE (PROMISE-5).
`grey-v1.0.123` rebuilt the Reports map at grey roll 1266 (RP e46462365): 23 REPORTING pages with grey counts of 2026-12-06 16:32 KL (8 new pages of B-110 and B-112b), rc-ship-rcv-bin item 7 live on RPPC Receiving, and 12 class A dashboard items not required (owner 2026-12-06 15:55 KL).
`grey-v1.0.124` rebuilt the Reports map at grey roll 1267 (RP 32dec73c2) with the B-156 builder: 25 REPORTING pages with grey counts of 2026-12-06 17:47 KL (new page master-operation), an Excel and PDF exports field on each page, 16 class A dashboard items not required and out of the class A open count, and 10 items built by B-152, B-153 and B-155 (class A open 25 to 3).
`grey-v1.0.125` added the B-158 EBS Customer Class (GET EBS-16 ora.customer CUST_CLASSIFICATION to res_partner.perodua_ebs_customer_class, and its field screen) and rebuilds the Reports map at grey roll 1269 (RP 18b113863) with the B-161 reasons: 27 REPORTING pages with grey counts of 2026-12-06 22:51 KL (new pages NG Summary and Import Containers), RPPC Receiving 1624 rows, live 67 to 70.
`grey-v1.0.126` added the grey roll 1270 rows: Target Time of the WOM customer Part Routing and Bay No and Arrived At of Job Order Inbound on the field screens, and the POST rows of the WOM route pull, the job order arrival, ora.customer and the EBS PO shipment match.
`grey-v1.0.127` added the B-178 change breaker notes of grey roll 1272: the EBS-16 and EBS-24 notes and the CUST_CLASSIFICATION note name the rows that rebind a Branch or a Dealer Classification and the source codes that RP lacks.
`grey-v1.0.128` added the notes of grey roll 1274: the EBS-2 term hold text of B-139 and the B-R28a MVP plan lock note of PROMISE-MVP.
`grey-v1.0.129` added the Reports map at grey roll 1274 (RP be7d456f8): 3 new REPORTING pages (Outlet Delivery Performance, Summary, Route Summary), page links of B-163..B-174, the B-161b decisions; class A open 2, built 44, not_required 12 The image `grey-v1.0.85` (the same without the Reports mode) was built and not pinned.
`grey-v1.0.130` shortened 4 POST texts that the page cut at 400 characters (EBS-16, EBS-24 breaker notes; EBS-2 TERM_ID note; ISS_CUSTOMERS_V CUST_CLASSIFICATION field note)
`grey-v1.0.131` set 4 shorter POST texts that the page cut at 400 characters (EBS-16, EBS-24 breaker notes; EBS-2 TERM_ID note; ISS_CUSTOMERS_V CUST_CLASSIFICATION field note) and shows the PROMISE-MVP B-R28a note (two 12-04 read notes joined; the page shows 10 notes)
`grey-v1.0.132` added the roll 1275 texts: Part Type as the WOM product category (B-WPT1) and the EDIE order number as the EBS PO DOCUMENT_NUM again (B-143R), with the Parts Type form sections on the field screens.
`grey-v1.0.133` added the roll 1276 text of B-187: a gear up AR invoice goes to EBS for a sales customer code 1 or 2 and bills its sales customer.
`grey-v1.0.134` added the texts of rolls 1276 and 1277: B-187 (a gear up AR invoice goes to EBS for a sales customer code 1 or 2) and B-190 (PSOS-6 needs no RP send; C10 is not asked for PPS).
`grey-v1.0.135` shortened the PSOS-6 blocker text of v1.0.134 to its limit of 400 characters.
`grey-v1.0.136` shortened the PSOS-6 blocker text of v1.0.134 to its limit of 400 characters (v1.0.135 was built with the same data as v1.0.134 and not installed).
`grey-v1.0.137` set the B-191 AR ship-to texts (EBS-2 note 1, ORIG_SYSTEM_SHIP_CUSTOMER_ID, ORIG_SYSTEM_SHIP_ADDRESS_ID) and the rp_ar_bill_to_sites field reasons of roll 1278
`grey-v1.0.138` set the RP source of ORIG_SYSTEM_SHIP_CUSTOMER_ID as two table.column values (v1.0.137 left it out)
`grey-v1.0.139` set the B-192 LUB_PO_NO texts (EBS-14, ISS_ORDERS.LUB_PO_NO) and the read after roll 1279
`grey-v1.0.140` set the B-194 Kitting Item texts (EBS-4, EBS-5, WOM-ORDER) and the field screens of roll 1280 (Products Stock quantities removed)
`grey-v1.0.141` added the debt batch 1208 texts of EBS-14 (LUB_PO_NO client value, PO_NAME_TOO_LONG, cancel by PO id), EDIE-PO and DOCUMENT_NUM (NOT SENT with the EBS PO job off) and EBS-2 (gear up and ship-to waits and holds) after roll 1285
`grey-v1.0.142` added the B-203 Gear Up ACCESSORIES-GU discount pair text of EBS-2 (roll 1286) and the B-208 GL cycle by Invoice Date and part texts of EBS-4 and EBS-5 (roll 1288)
`grey-v1.0.143` added the roll 1291 texts of EBS-11 (B-212 Manual PO price and ADS number), EBS-12/13 Paths, EBS-15 and the ora.supplier targets (B-216 plants), WOM-PARTNER, WOM-ORDER and the AILS targets (B-217 plant partners and shipperCode)
`grey-v1.0.144` added the roll 1294 EBS-11 trigger text: Submit / Retry of a Manual PO first prices each 0-price line from the supplier price list (RP 9a0ab3466).
`grey-v1.0.145` added the roll 1296 EBS-4/EBS-5 notes: one write is one journal of one ACCOUNTING_DATE; later invoice dates of a GL cost cycle go to new parts of its half month (REV-B2-1, RP 41010808c).
`grey-v1.0.146` added the roll 1299 EBS-11/12/13 vendor currency (B-228: PO header CURRENCY_CODE from the vendor currency, RATE fields; fixed RM removed), the EBS-4/EBS-5 GL rule notes of B-231 and B-234, and the roll 1300 WOM-PARTNER hold of a supplier plant code (RB1-P2-06, RP 6ae2de396).
`grey-v1.0.147` rebuilt the field screens from the capture of grey roll 1298 (v0.254.0, RP 42b544ef3): 3045 fields, 10021 places, B-217/B-218 keys placed, Sales Target Dashboard columns (oracle-view #146).
`grey-v1.0.148` added the roll 1301 rows: EBS PO RATE as exact decimal text above 0 with adapter 0.106.1 and RATE_STALE re-queue (B-236a), PO currency YEN or JPY (B-237), GL Site and Cost Centre from customer only for the outlet codes of gl_customer_segment_codes (B-236b) (RP ccb6cb438).
`grey-v1.0.149` added to the EBS-5 B-231 note the grey value of gl_customer_segment_codes (5:customer added 12:56 KL for the sales branches).
`grey-v1.0.150` added the roll 1302 rows: GL rules match also on Customer (B-239), the Entries tab and its one-rule-per-side constraint (B-240), and the 5xxxxx segment default (B-243) (RP 9bd5e3269).
`grey-v1.0.151` has the field screens of grey roll 1302 (oracle-view PR 147): the new Entries screen of Accounting Rules Setup, the Customer field of GL rules and the OrdPr No.
`grey-v1.0.152` added the roll 1305 rows: the EBS PO vendor read from adapter 0.106.0 (a PO not in RM goes only to 0.106.1), the write attempt record and the 15-minute safe read of a stale PO batch, the rate day check before the send, and the wait of a reversing GL line for its cost batch (RP bc7970fdf).
`grey-v1.0.153` added the roll 1306 row: the EBS PO line takes the PROMISE row and the Part Price in any currency (B-257) (RP c21efa224).
`grey-v1.0.154` added the roll 1308 row ISS-GEAR-UP: the GET feed ora.gear_up sets Kitting Item Gear Up from the GU_FLAG of the ISS price list lines (B-250, adapter 0.106.2) (RP 16e98d06f).
`grey-v1.0.155` set the roll 1309 texts: Resend to WOM of a Job Order (Inbound) after a LIVE-accepted Cancel in WOM, on WOM-ORDER and WOM-ORDER-CANCEL (B-267) (RP 7e2649042).
`grey-v1.0.156` rebuilt the field screens for grey roll 1308 (oracle-view PR 148, RP 16e98d06f): 3079 fields, 10110 places.
`grey-v1.0.157` set the roll 1310 rows: WOM-ORDER import job and plant shipper (B-261, B-266), WOM-PARTNER plant send, EBS-14 and EBS-13-DD PO number form POHQ (B-268), EBS-11 PO number note.
`grey-v1.0.158` set the B-269 ADM PO number form ADS1605N (EBS-11 note 7, DOCUMENT_NUM note).
`grey-v1.0.159` set the B-275 trigger of EBS-1 and PSS-11 (Skip SPIS / SPPS that starts a part).
`grey-v1.0.160` set the roll 1315 texts (L13 review P1 fixes): GL rule order with the Customer first (EBS-2, EBS-4, EBS-5, GL CODE_COMBINATION_ID, AR SEGMENT1-6), WOM import job Import Documentation and Resend plant partner (WOM-ORDER, WOM-PARTNER, AILS order fields), Gear Up feed company scope and STALE_PLAN (ISS-GEAR-UP).
`grey-v1.0.161` set the roll 1316 texts (T4 review): the WOM import job takes the Import Documentation that names the IDDI first, and the Gear Up STALE_PLAN check uses the newest read of any company.
`grey-v1.0.162` set the roll 1320 texts (B-253f/g): WOM /api/order sends the Case No as palletId of a case pallet line, with customerRef, requiredDate, jobType and the Import Documentation of the case PO; WOM Status I and NCR find a case line by its Case No (WOM-ORDER, WOM-INBOUND-STATUS, WOM-NCR).
`grey-v1.0.163` set the roll 1322 texts (B-279): EBS item creation also writes the item category rows (INV.MTL_ITEM_CATEGORIES_INTERFACE#, adapter 0.107.0) for a part type with an EBS category, and the PSS part master has the switch pss_insert_new_parts (EBS-1, PSS-11, settings page).
`grey-v1.0.164` set the roll 1323 texts (B-281): E-INVOICE-1 is ready (posted invoices and credit notes of dealer, stockist and export customers go to EINV.EINV_INVOICE_AR_DATA on ENTCP2, adapter 0.108.0), the EBS PO lines carry CLOSED_CODE, and the settings page has the einvoice group.
`grey-v1.0.165` set the roll 1323 and 1324 texts: B-281 (E-INVOICE-1 ready, EINV.EINV_INVOICE_AR_DATA on ENTCP2, PO line CLOSED_CODE, settings group einvoice) and B-284 (GL: a new part for receiving lines of a sent half month, Imported in EBS after the EBS check for a held batch; EBS-4, EBS-5, EBS-6).
`grey-v1.0.166` set the roll 1325 texts (B-286): PROMISE-1 part price fill ignores a PROMISE line of a vendor ended in EBS (new read of APPS.PO_VENDORS end dates, adapter 0.109.0 dataset rp_vendor_end_dates), and the Code mapping page has the two vendor end-date rows of the RP manifest.
`grey-v1.0.167` set the roll 1327 texts: B-287 (PROMISE-1 daily part price fill cron_part_price_fill 05:00 KL with its switch and bound) and B-288 (EBS-1: the item category goes as UPDATE rows after the EBS item exists, adapter 0.110.0; category target 10 sent fields; settings TRANSACTION_TYPE UPDATE).
`grey-v1.0.168` set the roll 1332 texts: B-282 (PSS-3: the DSS.T_PI_PO_REC_DTL PARTNO rule reads the item number and the ISS line key; PSS-8 and PSS-9 texts), B-101 (EBS-2: EXPORT keys of the AR discount and order class settings), B-104 (EBS-4 and EBS-5: GL customer segment codes) and F-1211-INTF/F-1211-OPOST (E-INVOICE-1: the job row is enabled and the row stays ready; EINV_INVOICE_AR_DATA ITMUNITPRICE, ITMSUBTOTAL and ITMDISCAMT); the manifest of RP 2f0160da6 adds issorder.lines:ORDERED_PART_NO.
`grey-v1.0.169` set the roll 1333 texts: B-300 (EBS-1: the item rows go to the target ebs_item_create with SET_PROCESS_ID as the constant 0; the settings item_set_process_id_from and item_set_process_id_to are removed); the manifest of RP af3f0e1fd adds the 8 ebsitem.interface rows.
`grey-v1.0.170` set the roll 1334 texts: B-302 (EDIE-PO, EBS-11, EBS-6: an EDIE PO takes its EDIE order number as its name; the RP number moves to perodua_rp_po_no).
`grey-v1.0.171` set the roll 1336 and 1337 texts: B-308 (PROMISE-4: the Model rows of a part come from ISSINT.ISS_PART_MODEL_V on ISS), B-317 (EDIE-PO: the supplier e-mail waits for the EDIE order number); the field screens of RP a393599d7 (PR 149).
`grey-v1.0.172` set the roll 1338 texts: B-310 (PSS-16: RP sends PSS order cancellations through program DSS.SVC_PROC_GET_CANCEL_PO, ready), with the code manifest of RP 5c7f020c1 (grey candidate 1339).
`grey-v1.0.173` set the roll 1340 texts: B-309 (the ISS order rows map new ISS order types at each tick; order_lookups each minute), and the B-315 note of roll 1339 (WOM-PRODUCT: a typed part Name goes with the WOM part send).
`grey-v1.0.174` set the roll 1341 texts: B-19 (EBS-10: transporter bills go to EBS AP, ready; EBS-15: the supplier feed fills transporter EBS ids with transporters=1).
`grey-v1.0.175` set the roll 1342 texts: B-22 (each Oracle unit code is its own RP unit, blank unit when Oracle has none; senders send the unit code; adapter 0.115.0).
`grey-v1.0.176` set the roll 1344 and 1345 texts: B-324 (compact Pallet No of 15 characters or fewer on the WOM order palletId) and the adapter version 0.115.0 in the unit code reasons.
`grey-v1.0.177` set the roll 1346 texts (debt batch 1215 P1 fixes, RP 691772539, adapter 0.116.0): EBS-1, EBS-5, PWS-1, EPAC-1, PSS-10 notes; field contract row base_numbers.
`grey-v1.0.178` set the roll 1346 op-units notes (EBS-10, PO lines target, ISS order lines UOM field, price rows) and the roll 1347 texts (B-329 ISS order unit texts in the manifest, B-330 price known rows UOM_CODE, B-331 EBS item hold, B-332 BOX unit holds the order; RP e8d320fa3, adapter 0.116.0).
`grey-v1.0.179` set the roll 1348 texts (B-333 ISS writer unit texts, B-334 EBS item category step and refusal hold, B-335 ISS package hold) and the mapping manifest of e3552a53d.
`grey-v1.0.180` set the roll 1349 texts (B-336 EBS item category step guard, B-337 ISS package line hold and list price wait) and the mapping manifest of ea171a1cd.
`grey-v1.0.181` set the roll 1350 texts (B-338 ISS unit state of each order line, B-339 EBS item write attempts and the category selection by done item line) and the mapping manifest of c1a879a0f.
`grey-v1.0.182` set the roll 1351 texts of B-340 ISS unit hold fixes and B-341 EBS item write fixes (live post_interfaces read 2026-12-15 12:29 KL, 5 field notes)
`grey-v1.0.183` set the roll 1352 texts of B-342 PSS ETA DSS_POID, B-343 PSS stock availability (PSS-13 ready) and B-344 EBS item ATTRIBUTE5 (live post_interfaces and interface_settings read 2026-12-15 14:24 KL)
`grey-v1.0.184` set PSS-13 PSS stock availability (job pss_stock_availability, DSS.SVC_POS_STOCK_AVAILABILITY) ready -> live: grey batches 433 to 449 all done, 200 lines each, written 14:24:09 to 15:06:13 KL, no error (read 2026-12-15 15:07 KL)
`grey-v1.0.185` set the roll 1354 note of B-350 on PSS-13 PSS stock availability (job pss_stock_availability, DSS.SVC_POS_STOCK_AVAILABILITY): AVAILABLE_QTY 0 for a lost or archived key, the old key set to 0 before a new key, duplicate keys held, refused batches wait for Retry or Cancel; state live unchanged (grey batch 509 done, read 2026-12-15 17:08 KL)
`grey-v1.0.186` set the roll 1355 texts of B-354 on PSS-2, PPS-2 and PSS-16 (an RP cancel of an ISS staging order writes ORDER_LINE_STATUS 43, a LINE_STATUS 43 row and the header by the roll-up, 71 CAN) and of B-355 on PSOS-2 and the VSALES DTL and HDR columns (a line-only cancel: CANCELLED, CANCEL_FLAG Y, CANCELLED_BY RP; the header only when all lines are cancelled); states unchanged (grey batches 558 and 560 done, read 2026-12-15 18:38 KL)
`grey-v1.0.187` set the roll 1356 texts of B-358 on PSS-11 (pss_insert_new_parts off by default: the PSS program inserts new parts, RP keeps updating its 7 rows), of B-359 on EBS-14 (one EBS PO for each LUB number, targets with the 3 EBS PO tables) and on EBS-9 and EBS-11 to EBS-13, and of B-356 on WOM-ROUTE (ready to live, cron every 30 minutes, supplier routes); interface_settings pss_insert_new_parts code default False (grey read 2026-12-15 20:51 KL)
`grey-v1.0.188` set the roll 1358 texts of B-363 on PSS-1, PPS-1, PSOS-1 and P-CIRCLE-1 (the ISS order feed keeps an order draft while a part has Status Inactive on Products, warning INACTIVE_PART; states unchanged) and B-363 field notes on ISS_ORDER_LINES ITEM_ID and ISS_ORDERS ORDER_STATUS, manifest ref a50a834df (texts read 2026-12-15 21:50 KL)
`grey-v1.0.189` set the roll 1360 texts of B-369 on EBS-11 to EBS-14 (a LUB line waits LUB_NOT_IN_ISS until ISS holds its LUB number; moved lines of an accepted LUB EBS PO wait LUB_REPLACE), on PSS-11 and PSS-12 (a packaging or Obsolete change of a part that awaits its SPIS/SPPS approval waits for its PSS row) and on WOM-ROUTE (place match: WOM owner record, supplier plant, company Code or supplier Reference); states unchanged, manifest ref 3d8356d33 (texts read 2026-12-15 23:27 KL)
`grey-v1.0.190` set the roll 1360 texts of B-369 R9 on PSS-1, PSOS-1 and P-CIRCLE-1 (the PSS, PSOS and P-Circle mock pull wizards skip an order that RP refuses, for example one with an Inactive part, make the other orders and report orderNo: reason); PPS-1 and states unchanged, manifest ref 3d8356d33 (texts read 2026-12-15 23:46 KL)
`grey-v1.0.191` set the roll 1366 text of B-380 (Pull by order keys: a Preparer types ISS order keys, the run reads them whatever ISS_SYNC, another Planner applies) in the trigger of PSS-1, PSOS-1, P-CIRCLE-1 and PPS-1; states unchanged, manifest ref dbcf6dba3
`grey-v1.0.192` set the roll 1373 text of B-382 (RP page SYSTEM GENERATION > ISS Order Runs: Pull now, Pull by order keys, run lines, Apply by another Planner) in the trigger of PSS-1, PSOS-1, P-CIRCLE-1 and PPS-1; states unchanged, manifest ref d8eacbb1a
`grey-v1.0.193` set the roll 1378 texts of B-407: the AILS POST /api/order target gets entity and warehouseCode (required, at most 10, from the WOM Entity Code and WOM Warehouse Code of the warehouse; staging Swagger copy of 2026-12-17), WOM-ORDER names stock.warehouse._perodua_wom_order_codes and gets a B-407 note (state live, WOM-ORDER-CANCEL unchanged), and the field screens put the two fields on Warehouses (oracle-view PR #151); manifest ref 470bb1f2a (texts read 2026-12-17 16:35 KL)
`grey-v1.0.194` set the roll 1389 texts of B-425: the DSI.GEN_MODEL_VIEW target of ora.car_model gets VARIANT (code rule VARIANTS from VARIANT and STATUS, rows with STATUS Active, to perodua_promise_variants; STATUS gets the same rule and loses its plan-only note), PROMISE-4 names dataset rp_car_models VARIANTS of adapter 0.121.0 and gets a B-425 note (state ready), and the field screens put PROMISE Variants on Car Model (oracle-view PR #152); manifest ref dcc8e4620 (texts read 2026-12-18 02:10 KL)
`grey-v1.0.195` set the roll 1390 texts of B-432: PROMISE-4 names dataset rp_car_models VARIANTS of adapter 0.122.0 (each code comes back exactly, a VARIANT with a comma is left out) and gets a B-432 note after the B-425 note (state ready; no field, target or field screens change); manifest ref ba9da7b4d (texts read 2026-12-18 03:01 KL)
`grey-v1.0.196` set the roll 1393 texts of B-437, B-438 and B-441: PSS-4 takes DUEDATE from the client function GET_DUEDATE through adapter 0.123.0 (state live; the probe of 2026-12-18 13:18 KL found the function not visible, so each insert holds with DUE_FUNCTION), the PSS-5 and PSS-6 blockers get the client DUEDATE rule, EBS-15 Supplier Lookup gets the EXTRA_TYPE set and vendor_types of adapter 0.124.0, EBS-10 gets a B-438 note, WOM-ROUTE sets the Part Route of the parts (B-441), and the field screens put EBS Vendor Type on the supplier screens (oracle-view PR #153); manifest ref d13533961 (texts read 2026-12-18 13:45 KL)
`grey-v1.0.197` set the roll 1395 text of B-443: EBS-15 Supplier Lookup notes that adapter 0.125.0 reads rp_suppliers in one pass with the same rows (probe 2026-12-18 14:44 KL: 2,934 rows equal, full read 156 s against 394 s); manifest ref 511cb7d5d (texts read 2026-12-18 15:00 KL)
`grey-v1.0.198` set the roll 1396 text of B-449: PSS-4 DUEDATE is the value of the client function ISSINT.GET_DUEDATE(OUTLETCODE, TRUNC(INVOICEDATE)) on ENTPP2, the home database of the write login, with no link; adapter 0.127.0 reads it before the insert; the SCC DUEDATE mapping notes say the same; manifest ref 1411a79f7 (texts read 2026-12-18 16:0x KL)
`grey-v1.0.199` set the roll 1398 text of B-451: EBS-15 Supplier Lookup note 2 says that adapter 0.128.0 reads each supplier page in parts (the vendor page, then the contacts and the OU-7 sites of its VENDOR_IDs), with the same rows and COUNT; probe 2026-12-18 16:18 KL: page 1 of 2,000 rows 1.3 s against 106 s
`grey-v1.0.200` set the roll 1403 text of B-471: EBS-15 Supplier Lookup note 6 says that RP sends transporter_vendor_ids (adapter 0.129.0), that SOURCE_SET TRANSPORTER_ID takes a listed open vendor, and that a listed VENDOR_ID ticks Is Transporter; /uat read 2026-12-21 16:15 KL: 10 of 10
`grey-v1.0.201` set the roll 1405 and 1406 rows: WOM-OUTBOUND-STATUS and TMS-DELIVERY-STATUS (TruckNo, ContainerNo, sub jobs by box), PSS-3 (one content list for each truck invoice), WOM-ORDER vesselSchedule (Export Shipment Arrangement Confirm), and the field screens of PR #154
`grey-v1.0.202` set the texts of roll 1412: transporters to WOM as role T, the WOM order status rules, and the AUTO PO row 1969.
`grey-v1.0.203` set the texts of roll 1414: the new feed of the West and East purchase costs, and the WOM Warehouse Code in products and users.
`grey-v1.0.204` set the field mapping of roll 1414 (feed ora.zone_unit_cost); `grey-v1.0.203` was not installed.
`grey-v1.0.205` set the field screens of roll 1414: four price fields on the Products screens (PR #155).
`grey-v1.0.206` set the field screens of rolls 1415 and 1416: Shipment on Shipping Instruction and Export Documentation, MVP Opening Balance and its import (PR #156).
`grey-v1.0.207` set roll 1417: the pallets to POWER (POWER-3 written), the new feed of the roll-out list, and the field screens of PR #157.
`grey-v1.0.208` set the texts of the export job order of roll 1418 (WOM order, WOM cancel, PSS stock) and the table Part Change Record of roll 1419.
`grey-v1.0.209` set the texts of one part from two POs on one pallet (B-515, roll 1420) and PO No on Job Order Inbound.
`grey-v1.0.210` set the POWER pallet texts (PCS, first receipt) and the field screens of rolls 1420 and 1421 (PO No, Held writes, WOM cancel, MVP Revised).
`grey-v1.0.211` set the receipts from POWER (GET row, ISS_PROCESS flag row, page POWER Receipts; roll 1422) and shows the columns of the roll-out list.
`grey-v1.0.212` set the interface pages and field screens to rolls 1423 and 1424: the Supplier of a part to EBS, POWER receipts, Required Date and Collection Date.
`grey-v1.0.213` set the WOM order and partner rows to roll 1426 (HQ 710001, a warehouse goes to WOM as a partner first), the POWER receipts to roll 1427, the note of the WOM or POWER part list to roll 1430, and the field screens Upload IDDI, Upload Content List and Shipment Document
`grey-v1.0.214` set the WOM and POWER rows and the screens Part Routing, Manual PO and Pallet Builder to rolls 1429 to 1438.
`grey-v1.0.215` set the PROMISE MVP row and the plant and route of the WOM job order to rolls 1441 to 1448.
`grey-v1.0.216` set the WOM job order route and plant rules, the RPPC invoice to PPS (built, no invoice yet), the lines that POWER closed, the orders of each RPPC at HQ, the LUB letter and the new screen fields to rolls 1449 to 1463.
`grey-v1.0.217` set the export document screens, the plant of the WOM job order and the PPS invoice rule to rolls 1464 to 1470.
`grey-v1.0.218` set the PPS invoice rule and the EBS transfer receipt to rolls 1470 to 1484, on /uat since 28 December 2026.
`grey-v1.0.219` set the interface rows of RP rolls 1503 to 1646 (read 2027-01-01 08:01 +08), with the new GET row of the retail price lists.
`grey-v1.0.220` sets the interface rows of RP rolls 1645 to 1652 (read 2027-01-01 13:26 +08), with the cancel of a PO in EBS.

The image holds the Oracle settings file and the password of the role
`oracle_view_rp` (owner decision of 2026-11-06). This repository holds no secret of
the tool. Read [Risks of the owner decisions](#risks-of-the-owner-decisions) before
you give a password to anyone.

Do the steps in this order.

### 1. The RP role (DB server)

1. Copy the verifier file of the image build to the DB server. The image build
   (`deploy/build-image.sh` of the `oracle-view` repository) writes the
   SCRAM-SHA-256 verifier of the role password to `secrets/rp_grey.verifier` in its
   output folder. The verifier is what PostgreSQL stores for the password; it is
   not the password. Copy only this file, never `rp_grey.password` next to it:

   ```bash
   scp OUTPUT_FOLDER/secrets/rp_grey.verifier YOU@DB_SERVER:
   ```

2. Create or update the role:

   ```bash
   sudo bash oracle-view.sh role --verifier-file ~/rp_grey.verifier
   ```

   The command takes only a file with one verifier line,
   `SCRAM-SHA-256$<iterations>:<salt>$<StoredKey>:<ServerKey>`; it refuses a
   password. It never asks for the password and stores nothing. The verifier goes
   to `psql` on standard input only, and stays out of the PostgreSQL log and the
   error text.

   The role gets `LOGIN`, `CONNECTION LIMIT 10`, `CONNECT` and `TEMPORARY` on
   `perodua_oracle2`, `USAGE` on the schema `public`, `SELECT, INSERT, UPDATE,
   DELETE` on all tables and views, `SELECT, USAGE, UPDATE` on all sequences, the
   same rights on new tables and sequences, `default_transaction_read_only = on`
   (the pages stay read-only; a Write run of the SQL console turns it off for its
   own transaction), `statement_timeout = 30s`,
   `idle_in_transaction_session_timeout = 60s` and `temp_file_limit = 8GB` (the
   temporary files of one session, for example a large file import: owner choice
   of 2026-11-09, when the DB server had 85 GB free of 99 GB). `temp_file_limit` is a
   superuser setting, so a session of the role cannot change it. It also gets the schema
   `ovb_stage` for the staging tables of Copy to RP (see
   [The staging schema ovb_stage](#the-staging-schema-ovb_stage)).

   **The rights of the owner of the database** (owner decision of 2026-11-09; it
   replaces the decision of 2026-11-06). The role is a member of the owner of
   `perodua_oracle2` (`odoo` on grey), granted `WITH INHERIT TRUE, SET FALSE`. So
   it has every right of that owner in the database: DDL, `DROP` and `TRUNCATE` on
   the Odoo tables, `CREATE` in `public` and new schemas. It cannot `SET ROLE` to
   the owner, so a table that it makes is its own. It does not get superuser or
   another role attribute (`NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION
   NOBYPASSRLS`). The command reads the owner from `pg_database` and stops before
   any change when the owner is a superuser (the rights of a superuser are every
   right on the server), or when `oracle_view_rp` owns `perodua_oracle2` or
   `perodua_oracle`: a different owner is needed first (the role of the App, not
   a superuser). It also stops before any change when the owner of
   `perodua_oracle` is a superuser and the command cleans that database (see
   below: a superuser would run the objects of the role that go to it, for
   example a `SECURITY DEFINER` function), and when `oracle_view_rp` owns another
   database or a tablespace (`REASSIGN OWNED BY` would give it to the owner of
   the database without a word). Give such a database or tablespace a different
   owner first, as `postgres` (`ALTER DATABASE` or `ALTER TABLESPACE`).

   A membership is for the whole server. On each other database of the same
   owner, the role gets the rights of the owner too: `CONNECT` (`pg_hba.conf`
   still decides where it can log in), `ALTER DATABASE` (for example
   `ALLOW_CONNECTIONS false`) from a session in `perodua_oracle2`, and
   `DROP DATABASE` from a direct client, outside a transaction. The role also
   gets the memberships of the owner. The rights check names these as
   information, never as a `FAIL`: the `INFO` lines `other databases of ...` and
   `other roles of which it is a member ...`. See
   [Risks of the owner decisions](#risks-of-the-owner-decisions).

   The command drops the role `oracle_view_ro` of an earlier
   bundle, after it ends its sessions and removes its rights in `perodua_oracle2`
   and `perodua_oracle`. To run it again is safe: it sets the same verifier and
   grants.

   **The old database `perodua_oracle`.** The earlier releases of this script and
   of the manual bundle gave the role its rights on `perodua_oracle`. The image
   does not read that database any more, so the command ends the sessions of the
   role there and removes all its rights there (`DROP OWNED BY`). `DROP OWNED BY`
   also removes the `CONNECT` and `TEMPORARY` rights of the role on every other
   database (a database is a shared object), and `deploy-db.sh` revokes the rights
   of `PUBLIC` on its database. So `perodua_oracle2` gets them again in the same
   transaction: a stop between the two changes nothing, and the tool keeps its
   way in. Without a right of its own there, no new session of the role can
   start there, because `PUBLIC` has no `CONNECT` there. But when the
   owner of `perodua_oracle2` (`odoo`) owns `perodua_oracle` too, the role keeps
   the rights of that owner there through its membership, and the `INFO` line
   `other databases of odoo` names `perodua_oracle`. So the role can also make
   objects there: before `DROP OWNED BY`, the command gives each object of the
   role there to the owner of `perodua_oracle` (`REASSIGN OWNED BY`) and names
   it. Nothing that the role made there is dropped. A table that a session of
   the role commits between `REASSIGN OWNED BY` and `DROP OWNED BY` would be
   dropped, so before the transaction the role gets `NOLOGIN` (no new session,
   also in `perodua_oracle2`) and its sessions in `perodua_oracle` end, each one
   waited for. After the `COMMIT`, the command ends the sessions of the role
   there again (a session that logged in right before the `NOLOGIN`) and gives
   the role its `LOGIN` back. When the command stops, the script gives the
   `LOGIN` back too, when the role had it before the run. When the server has no
   `perodua_oracle`, or when
   `perodua_oracle` does not accept connections (`ALLOW_CONNECTIONS false`, or a
   database half dropped), the command skips this step.
   After the grants, the line `no right on a database other than
   perodua_oracle2` of the rights check lists each other database where the role
   still has a right (a grant on that database, or a grant, a default privilege
   or an object in it). Such a database stops the command (exit status 1) before
   the `pg_hba.conf` check. Run this in that database, then run `role` again:

   ```sql
   BEGIN; DROP OWNED BY oracle_view_rp; GRANT CONNECT, TEMPORARY ON DATABASE perodua_oracle2 TO oracle_view_rp; COMMIT;
   ```

   `DROP OWNED BY` alone also removes `CONNECT` on `perodua_oracle2` (a database
   is a shared object): then the tool cannot connect until the next `role` run.
   `DROP OWNED BY` also drops the objects of the role in that database (a table
   that the SQL console made there, for example). To keep them, first run
   `REASSIGN OWNED BY oracle_view_rp TO OWNER;` in that database, with the owner
   of that database (`\l` in `psql`) as `OWNER`.

3. Read the output:

   | Part | Expected |
   | --- | --- |
   | `== Rights of oracle_view_rp` | Each line starts with `OK`, also `TRUNCATE on every table of public`, `CREATE in public`, `member of odoo, the owner of perodua_oracle2, with INHERIT TRUE, SET FALSE, ADMIN FALSE`, `no right on a database other than perodua_oracle2` (a right of the role itself), the three lines of the schema `ovb_stage` and `temporary files of a session up to 8GB (temp_file_limit=8GB)`. A `FAIL` line stops the command. The line of the membership also fails when the role can `SET ROLE` to the owner, or has `ADMIN` on it, through another role. The three last lines start with `INFO` and never stop it: `owns N objects outside the schema ovb_stage` (what the SQL console made, for example a table in `public`), `other databases of odoo, with its rights through the membership` and `other roles of which it is a member (also through odoo)` (`none`, or their names). A line end or another control character in a name shows as `\uXXXX` (for example `\u000a`), so each check stays on one line. |
   | `== Staging tables of Copy to RP` | The tables and materialized views in `ovb_stage`, each with its size on disk, and the total. `none` on a new role. The list changes nothing. |
   | `== TLS: SHOW ssl` | `ssl = on`. With `off`, see [TLS to the RP database](#tls-to-the-rp-database). |
   | `== Extensions that can write in a Read run` | `none`. With `dblink` or `postgres_fdw` in `perodua_oracle2`, a Read run of the SQL console can write through them. The command changes no right: that is an owner decision. |
   | `== pg_hba.conf check` | `RESULT: OK` (exit status 0). `RESULT: NOT OK` (exit status 3) or `RESULT: CHECK BY HAND` (exit status 4): do step 4. |

4. The command never edits `pg_hba.conf`. With `RESULT: NOT OK` it prints the
   line to add:

   ```
   host    perodua_oracle2    oracle_view_rp    192.168.23.13/32    scram-sha-256
   ```

   Back up the file, add the line above the first line of the printed list (or
   above the first `host` line), reload PostgreSQL (no restart) and check again.
   The command prints these commands with the `hba_file` of this server, for
   example:

   ```bash
   sudo cp -p /etc/postgresql/16/main/pg_hba.conf /etc/postgresql/16/main/pg_hba.conf.before-oracle-view
   sudo nano /etc/postgresql/16/main/pg_hba.conf
   sudo -u postgres psql -X -p 5432 -d postgres -c 'SELECT pg_reload_conf()'
   sudo bash oracle-view.sh role --check
   ```

   `role --check` does only the checks; it needs no verifier file. With
   `RESULT: CHECK BY HAND`, a line above the first matching line has a field that
   the check cannot read (`samehost`, `samenet`, a host name, `+group`, `@file`, a
   regular expression `/...`, `sameuser`, `samerole`, `samegroup`), and each of
   its other fields (type, database, user, address) can match: read those lines
   in the `hba_file`, then add the line above them. A line with a field that
   cannot match is not "check by hand", for example
   `host all +admins ::1/128 scram-sha-256` (IPv6: it never matches the IPv4
   address of the App server), `host replication +repl 10.0.0.0/8 scram-sha-256`
   (the database `replication`) and `host all +dba 10.1.2.3/32 scram-sha-256`
   (another address). A `pg_hba.conf` with an error line also gives
   `RESULT: CHECK BY HAND`: PostgreSQL does not load such a file, so first correct
   the lines of the list `pg_hba.conf lines with errors`. The check takes the rules in
   the order of PostgreSQL (`rule_number`, also through `include` files). It knows
   the transport: with `ssl = on` the tool connects with TLS, so a `hostssl` line
   matches and a `hostnossl` line does not; with `ssl = off` it is the other way
   round. A first matching line with `md5` is also `RESULT: OK`: the password of
   the role is a SCRAM-SHA-256 verifier, so PostgreSQL uses SCRAM through that
   line. `--app-ip ADDRESS` gives another address of the App server (default
   `192.168.23.13`) and `--pg-port PORT` another PostgreSQL port (default `5432`),
   to `role` and to `role --check`. The list `pg_hba.conf lines for oracle_view_rp
   on perodua_oracle` is empty: a line there is from an earlier release, and the
   check adds a `NOTE`. Change its database to `perodua_oracle2`, or delete it,
   then reload and check again.

   **A DB server set up with `deploy-db.sh`.** Each `deploy-db.sh` run writes its
   block for the database at the top of `pg_hba.conf`, from
   `# BEGIN perodua-db-deploy perodua_oracle2` to
   `# END perodua-db-deploy perodua_oracle2`. The block lets in only the App role
   and ends with `host "perodua_oracle2" all 0.0.0.0/0 reject`. A line for
   `oracle_view_rp` below the block never matches, and the next `deploy-db.sh`
   run deletes a line inside the block. When the file holds the block, the
   command tells you to put the line above the `# BEGIN perodua-db-deploy
   perodua_oracle2` line, and adds a `NOTE`. Each later `deploy-db.sh` run puts
   its block above the line again: after every `deploy-db.sh` run, run
   `sudo bash oracle-view.sh role --check` and move the line back above the
   block.

5. Delete the copy of the verifier file: `rm ~/rp_grey.verifier`.

#### The staging schema ovb_stage

Copy to RP (copy design, section 4.3) writes its staging tables to the schema
`ovb_stage` of `perodua_oracle2`, not to `public`. A release of the tool without
Copy to RP does not use the schema, and an empty schema does no harm. `role`
makes it when it is not there, and on each run gives the same rights again:

```sql
CREATE SCHEMA IF NOT EXISTS ovb_stage AUTHORIZATION oracle_view_rp;
REVOKE ALL ON SCHEMA ovb_stage FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA ovb_stage TO oracle_view_rp;
```

The role owns `ovb_stage` and the tables that it makes there, so it can create,
fill, empty and drop them. `PUBLIC`, and so the Odoo role, has no right on
`ovb_stage`. The rights check has three lines for the schema: `owns the schema
ovb_stage`, `USAGE and CREATE on the schema ovb_stage` and `no right of PUBLIC
on the schema ovb_stage`. With the rights of the owner of the database (owner
decision of 2026-11-09), the SQL console can also make tables in `public` and
new schemas: the role owns them. They are not staging tables: the `INFO` line
`owns N objects outside the schema ovb_stage` counts them and names the first
five (a table, a view, a sequence, a function or a schema), also a temporary
table of an open session of the tool. A role made by an earlier release of this
script has no `ovb_stage`, so `role --check` shows three `FAIL` lines: run
`role --verifier-file` again. When a schema `ovb_stage` of another owner is
already there, `role` changes nothing in it and gives no right there, and the
line `owns the schema ovb_stage` fails with the name of its owner: find out who
made it before you change its owner or drop it, then run `role` again.

**Disk use.** The staging tables are normal tables of `perodua_oracle2` on the
DB server: they use its disk, its WAL and the space of each backup of the
database (`pg_dump` of `perodua_oracle2` holds `ovb_stage` too). `role` and
`role --check` list them with their sizes (`== Staging tables of Copy to RP`).
`DELETE` of the rows does not give the disk back; `DROP TABLE` (or `TRUNCATE` of
a staging table) does. To see the tables:

```bash
sudo bash oracle-view.sh role --check
```

To drop a staging table that nobody needs any more (`NAME` from that list):

```bash
sudo -u postgres psql -X -p 5432 -d perodua_oracle2 -c 'DROP TABLE ovb_stage."NAME"'
```

To drop all the staging tables and keep the schema:

```bash
sudo -u postgres psql -X -p 5432 -d perodua_oracle2 <<'SQL'
SELECT format('DROP TABLE IF EXISTS ovb_stage.%I CASCADE', relname) FROM pg_class
 WHERE relnamespace = 'ovb_stage'::regnamespace AND relkind IN ('r', 'p') \gexec
SQL
```

A Write run of the SQL console of the tool can drop them too, as the role. A
dropped table cannot come back: to keep one, copy it first, for example
`sudo -u postgres pg_dump -p 5432 -d perodua_oracle2 -n ovb_stage -Fc -f /var/tmp/ovb_stage.dump`.

`drop-role` drops the schema `ovb_stage` with its staging tables and their data.
When `ovb_stage` holds tables (a materialized view counts as a table), it lists
them and stops before any change (exit status 1): run it again with
`--drop-staging` when the tables can go. Without tables it drops the empty
schema. A schema `ovb_stage` of another owner stays; `drop-role` drops only the
tables of the role in it: the materialized views first, then the tables, each
kind in one statement, so that a foreign key between two of them cannot stop
the drop. An object of another role that depends on one of them stops the
drop, and then nothing is dropped.

`drop-role` drops the schema with `CASCADE`, so it would also drop an object
outside `ovb_stage` that depends on an object in it, for example a view or a
foreign key in `public` on a staging table. When there is such an object,
`drop-role` names it and stops before any change (exit status 1), also with
`--drop-staging`. Remove the dependency first (for example `DROP VIEW`, or
`ALTER TABLE ... DROP CONSTRAINT`), then run `drop-role` again.

`drop-role` never drops what the role made outside `ovb_stage` (owner decision
of 2026-11-09): a table that the SQL console made in `public`, for example, is
data. After `ovb_stage`, it gives every other object of the role in
`perodua_oracle2` to the owner of the database (`REASSIGN OWNED BY
oracle_view_rp TO odoo`) and names each one, then removes the grants of the
role (`DROP OWNED BY`). It does the same in `perodua_oracle`, then drops the
role. In each database these steps are one transaction: a stop there changes
nothing there. While they run, the role has `NOLOGIN`; when the command stops,
the script gives the role its `LOGIN` back.

It stops before any change when `oracle_view_rp` owns `perodua_oracle2` or
`perodua_oracle`: its objects there would have no other owner to go to. A
different owner is needed first. It also stops before any change when the
owner of `perodua_oracle2` or of `perodua_oracle` is a superuser (a superuser
would run the objects of the role, for example a `SECURITY DEFINER` function),
and when `oracle_view_rp` owns another database or a tablespace
(`REASSIGN OWNED BY` would give it away without a word). Each `REASSIGN OWNED
BY` reads the owner of its database again, and stops its transaction for the
same reasons. A superuser can give the role a database, and
so can the SQL console: in PostgreSQL 16, `REASSIGN OWNED BY odoo TO
oracle_view_rp` checks the inherited rights, not `SET ROLE`. Then, as
`postgres` in that database, give the objects back to the role of the App
(`REASSIGN OWNED BY oracle_view_rp TO odoo`) and check the owner of the database
(`\l`), then run `drop-role` again.

#### TLS to the RP database

With `ssl = on` nothing is to do. With `ssl = off`, choose one:

1. Turn TLS on (recommended: the rows of the SQL console hold password hashes and
   keys). As root on the DB server, in the data folder
   (`sudo -u postgres psql -X -At -c 'SHOW data_directory'`):

   ```bash
   cd DATA_DIRECTORY
   sudo openssl req -new -x509 -days 825 -nodes -subj "/CN=192.168.23.12" -keyout server.key -out server.crt
   sudo chown postgres:postgres server.key server.crt
   sudo chmod 0600 server.key
   sudo -u postgres psql -X -d postgres -c "ALTER SYSTEM SET ssl = on" -c "SELECT pg_reload_conf()"
   sudo -u postgres psql -X -At -d postgres -c 'SHOW ssl'
   ```

   The last line prints `on`. `require` encrypts without a check of the
   certificate. Way back: `ALTER SYSTEM SET ssl = off`, then the reload.
2. Keep clear text between the servers (an owner decision): on the App server, set
   `OVB_RP_SSLMODE=prefer` in `/opt/perodua-oracle-view/oracle-view.env`, then run
   `sudo bash oracle-view.sh install`.

### 2. The container (App server)

Docker 25 or later (Engine API 1.44, for the `start_interval` of the health
check) is installed: `sudo bash install-dependencies.sh --role app`, then
`sudo systemctl enable --now docker`. With an older Docker engine, `install`
stops before it changes anything.

```bash
sudo bash oracle-view.sh install
```

When asked, enter the registry username and password for
`perodua-deploy.novutal.com`; the login is not kept on the server. On grey,
nobody types the registry password on the server (owner rule of 2026-11-10):
stream the image from the Mac and add `--no-pull`
([Install from a streamed image](#install-from-a-streamed-image)). The install:

- pulls the pinned image by its digest (with `--no-pull`: uses the pinned image
  that is on the server, and pulls nothing);
- makes the users `perodua` (admin) and `pm` (editor, the PM who edits the
  mapping) when the users file does not hold them. Each gets a random password.
  The passwords go once to `/opt/perodua-oracle-view/initial-login.txt` (root
  only) and are never printed;
- starts the container `oracle-view` on `127.0.0.1:8797` only, with a read-only
  root file system, a tmpfs `/tmp`, the state volume
  `oracle-view_oracle-view-state`, no capabilities, `no-new-privileges`, the
  limits of the settings and a health check of `/healthz`, and waits until it is
  healthy. When the users file changed since the last start, it makes the
  container again: the tool reads the users file at its start only;
- checks `http://127.0.0.1:8797/healthz` on the server.

Wait for `Installed: oracle-view-grey-v1.0.220`. Then read the first passwords:

```bash
sudo cat /opt/perodua-oracle-view/initial-login.txt
```

Keep the `perodua` password in a password manager. Give the `pm` password to the
PM in a safe way. Then delete the file (`uninstall` also removes it):

```bash
sudo rm /opt/perodua-oracle-view/initial-login.txt
```

The settings are in `/opt/perodua-oracle-view/oracle-view.env` (root, 0600). To
change one, edit the file and run `install` again. For an unattended install,
pass the keys of [oracle-view.env.example](scripts/oracle-view.env.example) with
`--config` and add `--non-interactive`, and `--no-pull` after a stream from the
Mac. Without `--no-pull`, the registry login must then exist on the server
(`sudo docker login perodua-deploy.novutal.com`).

| Setting | Default | What |
| --- | --- | --- |
| `OVB_MEM_LIMIT` | `1g` | Memory of the container, also the memory with swap. The App runs on this server too. |
| `OVB_PIDS_LIMIT` | `256` | Processes and threads of the container |
| `OVB_CPUS` | `1.5` | CPUs of the container |
| `OVB_RP_SSLMODE` | `require` | TLS to the RP database ([TLS to the RP database](#tls-to-the-rp-database)); `prefer` also allows clear text |
| `OVB_LIVE_TIMEOUT` | none: the image default, `300` | Seconds (5-3600) for each round trip of a live Oracle call of the Oracle view (Rows, Filter, Count rows, Check values, Check definition, Look up, Refresh) |
| `OVB_SQL_TIMEOUT` | none: the image default, `300` | Seconds (5-3600) for one statement of the SQL console |

The two time-outs are optional. Without a value, `install` gives the container no
such variable, and the default of the image applies. A key with no value
(`OVB_LIVE_TIMEOUT=`) in `--config` removes a saved value. The start lines of
`sudo docker logs oracle-view` show the values (`Live Oracle: ...` and
`SQL console: ...`), and `status` shows them in its `Time-outs:` line.

| Command | What it does |
| --- | --- |
| `sudo bash oracle-view.sh status` | The image, whether the pinned image is on the server (`Local:`), the settings, the users (names and roles only), the state volume and the answer of `/healthz` |
| `sudo docker logs oracle-view` | The log of the tool: the start lines, each login (` login `) and each SQL run (` sql-run `, never the statement) |

Checks: the `Health:` line of `status` says `http://127.0.0.1:8797/healthz answers
ok`. The log shows `RP database view: grey (192.168.23.12:5432/perodua_oracle2)` and
`Server mode: 2 users`.

### 3. The route (App server)

Add the route to the table of [https.sh](#https), then apply it. Keep a copy of the
table first:

```bash
sudo bash https.sh status
sudo cp -p /etc/perodua-https/routes.conf /etc/perodua-https/routes.conf.before-oracle-view
sudo sed -i -e '$a\' /etc/perodua-https/routes.conf
echo 'stgiss.perodua.com.my   /dev/oracle-view/   8797   strip,http' | sudo tee -a /etc/perodua-https/routes.conf
sudo bash https.sh apply
sudo bash https.sh status
curl -sS -o /dev/null -w '%{http_code} %{redirect_url}\n' -H 'Host: stgiss.perodua.com.my' http://127.0.0.1/dev/oracle-view/
```

- `strip` removes `/dev/oracle-view/` before the request goes to port 8797. `http`
  also serves the route on port 80 without the redirect to HTTPS, because the WAF
  of the grey environment connects to port 80
  ([Behind a TLS front on port 80](#behind-a-tls-front-on-port-80)).
- The longer path `/dev/oracle-view/` wins over the `/dev/` route of the App.
- The `curl` line prints `303` and a URL that ends with `/dev/oracle-view/login`.

### 4. Port 80 for the WAF only (App server, owner step)

The `http` option serves the login of the tool on port 80 without TLS. Any
computer that reaches the App server could try passwords there, past the WAF, and
read the cookie on the network. Let only the WAF nodes reach port 80. Port 80
serves every route of this server (also the App), so first make sure that only
the WAF uses it. Put the addresses of the WAF nodes in place of `WAF_1` and
`WAF_2` (one `allow` line for each node). ufw limits nginx on the host port; the
port of the container is on `127.0.0.1` only.

ufw uses the first rule that matches: `prepend` puts the WAF lines and the deny
line above an older rule that opens port 80. When ufw is off
(`Status: inactive`), first set the default for incoming traffic to allow, so that
`ufw enable` closes no other port of this server.

```bash
sudo ufw status verbose | sudo tee /root/ufw-status.before-oracle-view
sudo ufw status numbered | sudo tee -a /root/ufw-status.before-oracle-view
# Only when the status said "Status: inactive" (the next three lines):
sudo ufw default allow incoming
sudo ufw allow OpenSSH
sudo ufw enable
# Always: the deny line first, then the WAF lines above it.
sudo ufw prepend deny 80/tcp
sudo ufw prepend allow from WAF_2 to any port 80 proto tcp
sudo ufw prepend allow from WAF_1 to any port 80 proto tcp
sudo ufw status numbered
```

Lines 1 and 2 are the WAF lines, line 3 is `80/tcp DENY IN Anywhere`, and the
first `(v6)` line is `80/tcp (v6) DENY IN Anywhere (v6)`. An older ufw without
`prepend`: use `sudo ufw insert 1 ...` in the same order. From a computer that is
not a WAF node, this must not answer:
`curl -m 5 -sS -o /dev/null -w '%{http_code}\n' -H 'Host: stgiss.perodua.com.my' http://APP_SERVER/dev/oracle-view/login`.

### Users and data

The users file `/opt/perodua-oracle-view/users` has one line `name:role:<hash>`
for each user (role `viewer`, `editor` or `admin`). To add a user, make the line
with the image, add it to the file, and run `install` (it makes the container
again):

```bash
IMAGE=$(sudo docker inspect --format '{{.Config.Image}}' oracle-view)
sudo docker run --rm -it --network none --entrypoint python "$IMAGE" /opt/oracle-view/app/deploy/make_user.py NAME
sudo nano /opt/perodua-oracle-view/users
sudo bash oracle-view.sh install
```

`make_user.py` asks the role and the password two times (no echo) and prints the
line. To give `perodua` or `pm` a new random password, delete its line in the
users file and run `install`: the new password goes to `initial-login.txt`.
Every user must log in again after the container is made again.

The mapping edits of the PM and the audit of the SQL console are in the state
volume (`/var/lib/oracle-view/mapping_edits.sqlite` in the container). A new image
keeps them. Back them up with
`sudo docker cp oracle-view:/var/lib/oracle-view/mapping_edits.sqlite .`

### Install from a streamed image

Use this when the App server must not log in to the registry. On grey, nobody
types the registry password on a server (owner rule of 2026-11-10). The Mac has
the registry login: it streams the pinned image to the server over ssh, and
`install --no-pull` uses that image. With `--no-pull`, `install` never pulls,
never logs in to the registry and never asks a question. The users, the
settings, Compose and the health checks are the same as without it. For the
other kit scripts and for images that no kit script pins, see [Install from
streamed images](#install-from-streamed-images): `scripts/stream-image.sh`
streams the pin of `oracle-view.sh` too (`bash scripts/stream-image.sh grey
oracle-view.sh`).

1. On the Mac, in this repository, with Docker Desktop on the containerd image
   store, an ssh key that logs in to the App server without a question, and
   `sudo -n docker` (no password) for that user on the server:

   ```bash
   bash scripts/oracle-view-stream.sh --dry-run grey
   bash scripts/oracle-view-stream.sh grey
   ```

   `grey` is the ssh name of the App server. The script reads the pin from
   `oracle-view.sh`. When the pinned image is not on the Mac, it pulls it there.
   It gives the pinned image on the Mac its stream tag, `REPOSITORY:sha256-HEX`
   (HEX: the 64 digits of the pinned digest), streams `docker save` of that tag
   to `sudo -n docker load` on the server, and then checks the image there as
   `install --no-pull` does. It stops when the stream tag names another image on
   the Mac, and when `docker load` on the server prints `Error unpacking`. A
   server that has the pinned image gets nothing. `--dry-run` does the checks
   and prints the steps: it pulls, tags and loads nothing. ssh runs in batch
   mode (also `-T -a -x`, no forwarding, no local command, `-n` on each check)
   and sudo with `-n`, so the script never asks. It runs one stream at a time for
   each server: the host name and port that `ssh -G` gives for the ssh name.

   With Docker alone, the stream is these commands; `install --no-pull` prints
   them with the values of the pin:

   ```bash
   docker pull --platform linux/amd64 IMAGE
   docker tag REPOSITORY@DIGEST REPOSITORY:sha256-HEX
   docker save REPOSITORY:sha256-HEX | ssh grey 'sudo -n docker load'
   ```

   Save the stream tag, not the digest reference and not the release tag. An
   archive of a digest reference has no image name: `docker load` keeps it as a
   dangling image, and the digest reference does not find it. A release tag
   (`grey-v1.0.220`) can move to a later image: then the release before it becomes
   a dangling image, and the switch back to the last good release (`--pull
   never`) does not find it. Each digest has its own stream tag, so no later
   pin moves it.

   The pin must be one image manifest, or an index of one linux/amd64 image and
   its attestation manifests, as [Install from streamed
   images](#install-from-streamed-images) tells: the script runs
   `stream-image.sh` (`bash scripts/stream-image.sh grey oracle-view.sh`), with
   its checks, its lock for each server and its messages. The pin of
   grey-v1.0.220 is one manifest (`docker buildx imagetools inspect`,
   2026-11-11).

2. On the App server:

   ```bash
   sudo bash oracle-view.sh install --no-pull --non-interactive
   ```

   For a run that cannot add an option, the environment variable does the same:
   `sudo env OVB_NO_PULL=1 bash oracle-view.sh install --non-interactive`
   (`0` or no value: the pull as before; another value is a usage error).
   `KIT_NO_PULL`, the variable of every kit script, works the same way; when
   both variables have a value, the values must be the same.

`install --no-pull` finds the image by its digest reference
(`perodua-deploy.novutal.com/oracle-view@sha256:` and the pinned digest), and
checks that its registry digest, and on the containerd image store also its ID,
is the pinned digest. On the containerd image store the ID of an image is the
digest of its manifest (or of its index), and Docker checks the content against
it when it loads the image. Then it starts the image once, with no pull and no
network (`docker run --rm --pull never --network none`), so that an image whose
layers did not unpack stops the install. When the image is not there, or does not
start, `install` stops before any change (exit status 1) and prints what to do.
`status` shows the result of the check of the digest in its `Local:` line.

The classic image store (Docker without the containerd snapshotter) keeps no
registry digest for an image from `docker load`. So `install --no-pull` cannot
check such an image against the pin: on that store it uses only an image that a
pull brought before, and otherwise stops with a message, before any change.
`oracle-view-stream.sh` agrees: on a server with the classic store it streams
nothing, and stops when that pulled image is not there; it also stops when the
Mac uses the classic store. In `docker info`, the containerd image store shows the
line `driver-type: io.containerd.snapshotter.v1`; grey has it (Docker 29.8.1,
2026-11-10). To switch an engine, add `"features": {"containerd-snapshotter":
true}` to `/etc/docker/daemon.json` and restart Docker. After the switch, Docker
does not show the images and the containers of the classic store (they stay on
the disk and come back when you switch back): make the containers of the server
again.

Do not switch the image store of the grey App server while owner rule C1
applies: while the grey App runs on an Oracle DB, nobody runs `deploy-app.sh`,
`service.sh`, `rollback.sh`, `restore.txt` or `grey-oracle-sync-wayback.sh`
there, and a switch needs the containers of the App made again.

### Upgrade

A later version of this repository pins a later image. Run its `install`
(with `--no-pull`, stream the new pin from the Mac first: [Install from a
streamed image](#install-from-a-streamed-image)): the users, the settings and the
state volume stay. If the new image does not become
healthy, the last release that did runs again with its settings, and the settings
that failed are kept in `oracle-view.env.failed`. Every user must log in again.

A release that changes the database of the image (as `grey-v1.0.2` did, to
`perodua_oracle2`) needs two steps before its `install`:

1. On the DB server, run `sudo bash oracle-view.sh role --verifier-file
   ~/rp_grey.verifier` of the new release
   ([The RP role](#1-the-rp-role-db-server)). It gives the role its rights on the
   new database and removes them on the old one.
2. Add the new `pg_hba.conf` line that `role` prints, then reload
   ([step 4](#1-the-rp-role-db-server)).

A release of this repository that adds a right to the role (as the schema
`ovb_stage` of Copy to RP, or the membership in the owner of the database) needs
step 1 too: before it, `role --check` shows a `FAIL` line for each new right.

Without them the new image cannot connect and does not become healthy: then the
last release runs again. After step 1 that release cannot connect, because
`role` removed the rights of the role on its old database. To go back to a
release before grey-v1.0.2, give the role its old rights on its old database
`perodua_oracle` again: on the DB server, run the `role` command of the script
of that release. Its `pg_hba.conf` line for `perodua_oracle` must also be there.

### From the manual install

If the App server runs the manual install of the `oracle-view` repository
(`deploy/grey`, from `/opt/oracle-view`), `install` stops while its container
exists. Change to this script in this order:

1. Take the route out: delete its line in `/etc/perodua-https/routes.conf`, then
   run `sudo bash https.sh apply`. `uninstall-app.sh` refuses while the line is
   there.
2. Remove the manual install without `--purge`, so that the state volume stays:
   `sudo bash ~/grey-app/uninstall-app.sh`.
3. Install with the settings of the manual install, which are a valid `--config`:

   ```bash
   sudo bash oracle-view.sh install --config /opt/oracle-view/.env
   ```

   It uses the same state volume (the same Compose project, `oracle-view`), so the
   mapping edits and the SQL audit stay. It makes new users with new passwords. To
   keep the old users and their passwords instead, copy the old users file over
   the new one, delete the new `initial-login.txt` (its passwords do not work any
   more) and run `install` again:

   ```bash
   sudo cp /opt/oracle-view/users /opt/perodua-oracle-view/users
   sudo rm /opt/perodua-oracle-view/initial-login.txt
   sudo bash oracle-view.sh install
   ```

4. Delete the folder of the manual install. It holds the old users file with the
   password hashes, `.env` and `compose.yml`:

   ```bash
   sudo rm -rf /opt/oracle-view
   ```

   The state volume `oracle-view_oracle-view-state` (the mapping edits and the
   SQL audit) is a Docker volume, not in that folder: it stays.

5. Put the route back ([step 3](#3-the-route-app-server)).

On the DB server, `role` updates the role of the manual install in place, and
removes its rights on `perodua_oracle` when an earlier bundle gave them.

### Uninstall

Do the steps in this order.

| Part | Commands |
| --- | --- |
| Port 80 rules (App server), if you added them | `sudo ufw delete allow from WAF_1 to any port 80 proto tcp`, the same for `WAF_2`, `sudo ufw delete deny 80/tcp`. When step 4 turned ufw on: `sudo ufw disable` and the default of before (`/root/ufw-status.before-oracle-view`) |
| Route (App server) | `sudo cp -p /etc/perodua-https/routes.conf.before-oracle-view /etc/perodua-https/routes.conf`, then `sudo bash https.sh apply` |
| Container (App server) | `sudo bash oracle-view.sh uninstall`, then type `oracle-view`. It removes the container, `initial-login.txt` and the files `install` made. The state volume, the users file and the image stay; `install` uses them again. `--purge` also removes the state volume (the mapping edits and the SQL audit), the users file and every local image of `perodua-deploy.novutal.com/oracle-view`. It lists what it removed. When a step fails, it also lists what it did not remove, keeps the deployment and exits 1: correct the cause, then run it again |
| Role (DB server) | `sudo bash oracle-view.sh drop-role`, then type `oracle_view_rp`. It ends the sessions of the role, removes its rights in `perodua_oracle2` and in `perodua_oracle` (when it exists, so that an old grant cannot make the drop fail) and drops it (also `oracle_view_ro` of an earlier bundle). It skips a `perodua_oracle` that does not accept connections. It also drops the schema `ovb_stage` with the staging tables of Copy to RP and their data: when `ovb_stage` holds tables, it lists them and stops before any change; run it again with `--drop-staging` when they can go. It also stops when an object outside `ovb_stage` depends on an object in it ([The staging schema ovb_stage](#the-staging-schema-ovb_stage)). The other objects of the role in `perodua_oracle2` and `perodua_oracle` (what the SQL console made, for example a table in `public`) stay: it gives them to the owner of that database and names them. It stops before any change when `oracle_view_rp` owns one of these databases: a different owner is needed first. Rows that the SQL console changed stay changed |
| `pg_hba.conf` line (DB server), if you added one | `sudo cp -p HBA_FILE.before-oracle-view HBA_FILE`, then `sudo -u postgres psql -X -d postgres -c 'SELECT pg_reload_conf()'` |
| Registry | Delete the tag `oracle-view:grey-v1.0.220` and the tags of earlier releases when nobody needs them: each image holds the secrets |

`uninstall` and `drop-role` without a terminal, or in a non-interactive run
(`--non-interactive` or `KIT_NON_INTERACTIVE=1`), need `--confirm oracle-view`
and `--confirm oracle_view_rp`. `--drop-staging` is not a confirmation:
`drop-role` needs both when `ovb_stage` holds tables.

### Risks of the owner decisions

The owner decided (2026-11-06) on the maximum rights for the SQL console and on
the credentials in the image, and (2026-11-09) on every right of the owner of
the database for the SQL console. `oracle-view.sh` changes none of these
decisions. On the grey environment this means:

- An editor (the `pm` user) can read every RP password hash
  (`res_users.password`), API key (`res_users_apikeys`) and mail server password
  (`ir_mail_server.smtp_pass`), and every system parameter
  (`ir_config_parameter`) of `perodua_oracle2`, the live grey Odoo database. The
  console masks no value.
- An editor can change the password of any RP user, also the admin, and so take
  over the grey App. A `DELETE` or an `UPDATE` can break the App.
- An editor can change, empty and drop every table of `perodua_oracle2` (DDL,
  `TRUNCATE`, `DROP TABLE`), and so stop the grey App. Only a backup gives a
  dropped table back.
- The membership in the owner (`odoo`) is for the whole server. The role has
  every right of `odoo` on each other database that `odoo` owns, also on the
  database itself: `ALTER DATABASE` (for example `ALLOW_CONNECTIONS false`)
  from a session in `perodua_oracle2`, and `DROP DATABASE` of such a database
  from a direct client, outside a transaction. It also gets the memberships of
  `odoo`, and it can end the sessions of `odoo`, so those of the grey App
  (`pg_terminate_backend`). `pg_hba.conf` limits only where the role logs in.
  The `INFO` lines `other databases of odoo` and `other roles of which it is a
  member` of `role --check` name them.
- A Write run can give every object of `odoo` in `perodua_oracle2` to the role
  (`REASSIGN OWNED BY odoo TO oracle_view_rp`: PostgreSQL 16 checks the
  inherited rights there, not `SET ROLE`), also the databases that `odoo` owns.
  The `INFO` line `owns N objects outside the schema ovb_stage` then shows them.
  `drop-role` gives such objects back to the owner of the database, and stops
  while the role owns the database itself, another database or a tablespace.
- The Oracle account of the image (ISSINTUSR) reaches 5 more databases through
  its DB links (ENTGP2, ENTJP2, ENTRP2, ENTCP2, CRMDB). The console can write
  where that account may write.
- The Oracle credentials and the RP role password are in the image: every account
  that can pull it, and every saved image file, holds them.
- The tool shares `https://stgiss.perodua.com.my` with RP Odoo (`/dev/`) and the
  ISS-Oracle API (`/api/`). A script of such an App (for example a stored XSS)
  can use the session of a logged-in user of the tool and run the SQL console as
  that user. A host name of its own for the tool (a route with its own host, the
  WAF and a certificate) stops this.
- The Read mode of the console stops a mistake, not a function that commits by
  itself (an Oracle autonomous transaction, a call through a DB link, `dblink` of
  PostgreSQL).
- Port 80 serves the login of the tool in clear text to the WAF. Step 4 limits it
  to the WAF nodes.

## HTTPS

`https.sh` puts nginx with HTTPS in front of the services of one server. The
host names can point at that server directly (A records: nginx listens on IPv4
only). They can also reach it through a WAF or another front proxy, such as a
cloud WAF, a CDN or F5. Such a front sends HTTPS to port 443 of this server, or
plain HTTP to port 80 for the routes with the `http` option: see
[Behind a WAF or another front proxy](#behind-a-waf-or-another-front-proxy).
One table, `/etc/perodua-https/routes.conf`, lists the server's host names, paths
and local ports; the certificate request (CSR), the certificate check and the
nginx configuration all come from it. Run the commands from the `scripts` folder.

### First time

1. **The table.** The first run creates it from
   [https-routes.conf.example](scripts/https-routes.conf.example) and stops. Fill
   it in:

   ```bash
   sudo bash https.sh csr
   sudo nano /etc/perodua-https/routes.conf
   ```

   One line per host name and path:

   ```
   # HOST                          PATH        PORT   OPTION
   stgissrp.perodua.com.my         /dev/       8110
   stgissrp.perodua.com.my         /uat/       8111
   api.example.perodua.com.my      /dev/api/   8000   strip,api
   ```

   Paths are forwarded as they are; `strip` removes the path first, for a service
   that expects `/`, such as the ISS-Oracle API published under `/dev/api/`. A port
   that is not known yet can be `-`: the host name is in the certificate, and nginx
   answers 404 for it until the port is set and `apply` runs again (the template
   has WOM and TMS like that). `http` also serves the route on port 80, for a TLS
   front that connects to port 80: see
   [Behind a TLS front on port 80](#behind-a-tls-front-on-port-80). `api` closes
   the documentation pages of an API and limits its requests: see
   [An API route](#an-api-route). OPTION is one of these words, or several of them
   separated by commas without spaces, in any order, such as `strip,http,api`.
   Put every host name that needs HTTPS in the table now: the certificate is
   requested for exactly these names.
2. **The certificate request (CSR).**

   ```bash
   sudo bash https.sh csr
   ```

   It makes the private key `/etc/perodua-https/key.pem` (RSA 2048) and the request
   `/etc/perodua-https/request.csr` for every host name of the table (the first
   one is the CN, all of them are subject alternative names), and prints the
   request. Send only the request to the certificate issuer, never the key;
   `sudo cat /etc/perodua-https/request.csr` prints it again. The subject is the one GICT
   asks for (`/C=MY/ST=Selangor/L=Rawang/O=Perusahaan Otomobil Kedua Sdn Bhd/OU=GICT`);
   `--subject` sets another one, without the CN.

   If a request made by hand, with its own key, was already sent, do not send
   another: take that key over, so that the certificate the issuer returns fits it
   (an encrypted key asks for its pass phrase once: nginx needs it unencrypted):

   ```bash
   sudo bash https.sh csr --key /path/to/that.key
   ```
3. **The certificate.** Copy what the issuer returns to the server and install it,
   with the issuer's chain as a second file if it came separately:

   ```bash
   sudo bash https.sh install-cert certificate.cer chain.p7b
   ```

   PEM, DER and PKCS #7 (`.p7b`, also as Microsoft CAs label it) are read. The
   certificate must belong to the key, cover every host name of the table, be
   valid now and verify with its chain.

   **Or from Let's Encrypt with records by hand**, instead of steps 2 and 3, when
   there is no acme-dns server: the DNS administrator adds one TXT record per host
   name in the domain's public DNS for each certificate. The first run prints all
   of them and stops:

   ```bash
   sudo bash https.sh letsencrypt --manual --accept-tos
   ```

   ```
   _acme-challenge.stgiss.perodua.com.my TXT "rgTepGogD-f1UpXVImshaGXVoJ6X4KLkT8kzuZbYXzg"
   ```

   Once they are in public DNS, run the same command again: it looks them up with
   public DNS servers (8.8.8.8, 1.1.1.1, or `--dns-resolvers`), then has Let's
   Encrypt check them and installs the certificate (valid 90 days). `--no-dns-check`
   skips that look-up when this server cannot reach public DNS. There is no timer:
   to renew, run the same command again in the last 30 days; it prints new records.
   The server needs Docker and outbound HTTPS to Let's Encrypt and Docker Hub
   (acme.sh image); the private key stays on the server.

   **Or from Let's Encrypt**, instead of steps 2 and 3: `letsencrypt` gets the
   certificate for the same table, key and request, and a daily timer renews it.
   Let's Encrypt checks each host name through a DNS record that the customer's
   DNS administrator creates once. The first run prints these records and stops:

   ```bash
   sudo bash https.sh letsencrypt --accept-tos
   ```

   ```
   _acme-challenge.stgissrp.perodua.com.my CNAME 3f0c7a1e-5b2d-4c3e-9a8f-0d1e2f3a4b5c.acme.novutal.com
   ```

   Once the records exist, run the same command again. The server needs Docker,
   `dig` and outbound HTTPS to Let's Encrypt and `acmedns.novutal.com`. The private key
   stays on the server; the host names become public in the Certificate
   Transparency logs. See
   [DEPLOYMENT.md](docs/DEPLOYMENT.md#https-certificate-from-lets-encrypt).
4. **nginx.** With every port filled in:

   ```bash
   sudo bash https.sh apply
   sudo bash https.sh status
   sudo bash https.sh diagnose
   ```

   `apply` installs nginx if needed, with apt-get: the server needs the Ubuntu
   package mirrors, or an apt proxy. It then writes `/etc/nginx/conf.d/perodua-https.conf`:
   port 80 redirects to HTTPS (except the routes with `http`), and on 443 each
   host forwards its paths to `127.0.0.1:PORT` and answers 404 for any other
   path. On 443, a host name that is not in the table, and the server's IP
   address, get the connection closed without an answer. A front that connects
   to 443 without the host name in TLS (SNI) still reaches the host name that it
   sends in the `Host` header. A front or a health check that connects to 443
   must send HTTP/1.1 with a host name of the table in the `Host` header: a
   request without `Host`, or with the IP address in it, also gets the
   connection closed. Earlier versions of `https.sh` answered these requests
   with the first host name of the table. On a server that already runs
   `https.sh`, make sure before `apply` that no monitor, health check or front
   calls port 443 with the IP address or another name. The services get the
   host name, `X-Forwarded-Proto: https` and the caller's address in
   `X-Forwarded-For` and `X-Real-IP`, replacing whatever the caller sent. The
   Odoo session cookie
   (`session_id`) gets `Secure` and `SameSite=Lax`, so browsers send it over HTTPS
   only, on every port. `apply` sends no `Strict-Transport-Security`: making these
   host names HTTPS-only in browsers for a long time is the customer's decision,
   and hard to undo. Ports 80 and 443 must be
   free for nginx: another program there, or an nginx of another installation
   (one that is not on the PATH, such as a build in `/usr/local/nginx`), stops
   `apply` before anything changes. `apply` also refuses host names that another
   nginx file serves, such as a copy of the HTTP-only
   `docs/front-proxy.example.conf`: remove that file first. It also refuses
   another nginx file that is already the default server for port 443 (a line
   such as `listen 443 ssl default_server;`), because the block that closes the
   unknown host names must be that default server: remove `default_server` from
   that line, or the file, then run `apply` again. The change is kept only
   if `nginx -t` accepts it and nginx then runs it; otherwise the previous
   configuration comes back. If ufw is active, allow ports 80 and 443 (`apply`
   prints the command). `status` shows the certificate, its expiry, whether nginx
   is installed (if not, `apply` installs it), whatever would stop `apply` on ports
   80 and 443, and every route (a route with `http` also with its answer on port
   80, a route with `api` with `API: docs closed, rate limited`). `diagnose`
   changes nothing. It checks the ports, the nginx files and each host name:
   HTTPS on this server, HTTP on this server (the redirect to `https://`, or on
   a route with `http` the same answer as HTTPS) and, with `--front ADDRESS`,
   the path through a WAF or another front proxy. It also finds recent redirect
   loops in the access log. See
   [Behind a WAF or another front proxy](#behind-a-waf-or-another-front-proxy).

Behind HTTPS, the App's `PUBLIC_BASE_URL` starts with `https://` (in the grey
environment `https://stgiss.perodua.com.my/dev`, see
[Sign in once](#sign-in-once-v105)), and every service listens on `127.0.0.1`
only (`BIND_IP=127.0.0.1`), so that browsers reach it through nginx
([DEPLOYMENT.md](docs/DEPLOYMENT.md)).

### Behind a WAF or another front proxy

A front is a WAF, a CDN, F5 or another proxy between the browsers and this
server. The browser connects to the front. The front then connects to this
server: this is the back-to-source connection, and this server is the origin.
Each host name can be a separate entry on the front, with its own settings.

**The redirect loop.** On this server, port 80 answers each route without
`http` with a redirect (301) to `https://` with the same host name and path.
Port 443 serves the routes. A front that sends HTTPS requests to port 80 for a
route without `http` therefore gets the redirect back for every request. The
browser asks again, and the front asks port 80 again: a redirect loop. Edge and
Chrome stop with `ERR_TOO_MANY_REDIRECTS` ("redirected you too many times").
Huawei Cloud WAF documents this case:
[Why Was My Website Redirected So Many Times?](https://support.huaweicloud.com/eu/trouble-waf/waf_01_0117.html)
The [record of 2026-10-08](docs/WAF-REDIRECT-LOOP-2026-10-08.md) shows such a
loop in the grey environment. To stop the loop, use setup A or setup B for the
host name.

**The two setups.** Choose one for each host name. Both work with `https.sh`.

| | A: HTTPS to port 443 | B: HTTP to port 80 |
|---|---|---|
| The front connects to | Port 443 of this server, over HTTPS | Port 80 of this server, over plain HTTP |
| On this server | No change | Add `http` to each route that the front sends to port 80, then run `apply`. See [Behind a TLS front on port 80](#behind-a-tls-front-on-port-80). |
| The connection from the front to this server | Encrypted | Not encrypted |
| Port 80 for other callers | Redirects to `https://` | Serves the `http` routes to any caller that reaches it, without encryption |
| `http://` addresses of the browsers | The front can forward them to port 80: this server redirects them to `https://` | The front must redirect them to `https://` itself |
| On the grey DEV server (2026-10-09) | `stgissrp`: GICT forwards it to port 443 | `stgiss`, `stgisssp` and `stgisscp`: the owner's decision. The WAF connects to port 80, and port 80 of the App server serves the App to it. It is not known whether the kit's `http` routes or a hand-written nginx file serve port 80 there (the [record](docs/WAF-REDIRECT-LOOP-2026-10-08.md#still-open)). |

In setup A, both connections are encrypted: from the browser to the front, and
from the front to this server. Setup B has the risks in
[Behind a TLS front on port 80](#behind-a-tls-front-on-port-80). Know them
before you choose B.

**What the front must do:**

| Item | Setting |
|---|---|
| Back-to-source protocol and port | Setup A: HTTPS, port 443 of this server. Setup B: HTTP, port 80 of this server, only for the routes with `http`. |
| `Host` header | The original host name, such as `stgiss.perodua.com.my` |
| TLS server name (SNI) | Setup A: the same host name is recommended. A front without SNI still works: the `Host` header selects the host name (see `apply` above). |
| Query string and `Location` headers | Unchanged. The sign-in hand-over sends absolute `https://` addresses of the other host names. |
| The cookie `__Host-perodua_bind_<env>` (v1.2.2 or later) | Unchanged, with `Path=/`: no other path, name or flags, and not removed. `<env>` is the path of `PUBLIC_BASE_URL`, such as `dev`. Without it nobody can sign in: the App answers `binding_missing`. |
| The `Origin` and `Sec-Fetch-*` headers (v1.2.2 or later) | Passed unchanged. The module names refuse a sign-in whose `Origin` is not stgiss, so a changed header stops every sign-in. |
| Redirects (3xx) | Not cached |
| Read and write timeouts to this server | 720 seconds or more, for long reports and imports |
| Upload size | 128 MB or more |
| The App API path (`/dev/uiux/api/`, `/uat/uiux/api/`) | No JavaScript challenge (anti-crawler) and no CC "verification code". The page calls the API in the background and cannot show a challenge. |
| Certificate for the browsers | Covers every host name that the front serves |
| Back-to-source addresses | The front's owner gives the full list of address ranges. Then a firewall can allow port 443 (setup A) or port 80 (setup B) only from these ranges, and port 443 also from the networks that need the direct path, such as support PCs. |

**The front must not:**

- **Send requests to port 80 for a route without `http`.** This makes the
  redirect loop above.
- **Send requests to the App port (8110) or to another port of the services.**
  These ports bypass the nginx of `https.sh`: the session cookie does not get
  `Secure`, the App does not get `X-Forwarded-Proto: https`, and the `api`
  limits do not apply. With `BIND_IP=127.0.0.1`, as on the grey DEV server,
  port 8110 listens on this server only, and a front cannot reach it.

In the access log of this server, the sender of each request is the front, not
the browser. nginx replaces `X-Forwarded-For` and `X-Real-IP` with the address
that connects to it, so the services also see the front's addresses. The limit
of an `api` route is then for each front address
([An API route](#an-api-route)).

**Check the path of each host name:**

- **On this server:**

  ```bash
  sudo bash https.sh diagnose
  sudo bash https.sh diagnose --front ADDRESS[:PORT]
  ```

  `diagnose` changes no file, does not reload nginx and needs no certificate.
  `--front` gives an address of the front (port 443 if there is no port). Use
  an address that the PCs resolve for the host name (`nslookup HOST` on a PC).
  Without `--front`, `diagnose` uses the address that this server resolves for
  each host name. It skips that check with a `NOTE` when there is no address,
  or when the address is one of this server's own. When the host names have
  different front addresses, run `diagnose` once with an address of each host
  name, and read the line of that host name.
  `--access-log FILE` and `--error-log FILE` read other logs (the defaults are
  `/var/log/nginx/access.log` and `/var/log/nginx/error.log`).

  Each line under a section starts with `OK`, `PROBLEM` or `NOTE`:

  | Section | What it checks |
  |---|---|
  | `Ports:` | Ports 22, 80, 443 and the port of each route: listening on all networks, on this server only, or not listening |
  | `nginx files:` | The nginx files that listen on ports 80 and 443 (`nginx -T`). A `NOTE` when Ubuntu's default site answers other names on port 80. The default server of port 443 in the file of `apply` gives no `NOTE`. A `NOTE` for each other nginx file that serves a host name of the table on port 80 or 443, such as a hand-written front file or a changed default site: `apply` refuses these names, and nginx uses the file that it reads first. The `NOTE` gives the steps in this order: first add `http` to each route that a TLS front reaches on port 80, then remove the file and run `apply`. `nginx -T` creates a missing log file of nginx, so `diagnose` does not run it, and gives a `NOTE`, when the access log or the error log that it reads, or a log file that `nginx -V` names, does not exist. |
  | `Host names:` | For each host name and path: HTTPS on this server, and HTTP on this server. For a route without `http`, HTTP must be a 301 to `https://` with the same host name and path. For a route with `http`, HTTP must give the same answer as HTTPS. A 301 there is a `PROBLEM`: run `apply`, or remove the other nginx file that serves the name. For a route without `http`, the same answer as HTTPS on port 80 is a `PROBLEM` too: another nginx file serves the route on port 80, or `http` was removed after the last `apply`. If a TLS front connects on port 80 for that route, first add `http` to it. Otherwise `apply` makes port 80 redirect, and the front loops. For each host name, one time: the path through the front, with at most 5 redirects. The check uses the first route without `http` that has a known port, else the first route with a known port. A redirect to the same address, or too many redirects, is a `PROBLEM`: for a route without `http`, the front sends HTTPS requests to port 80 of this server. The line gives the two remedies: setup A on the front, or `http` on the route (setup B). |
  | `Access log:` | The 301 answers by sender address (the top 5). A redirect loop is 5 or more 301 answers within 10 seconds for the same sender, request and browser (user agent). A loop in the last 30 minutes is a `PROBLEM`, with the two remedies. An earlier loop is a `NOTE` that gives its age in minutes. `diagnose` reads the whole current file, not the rotated files. |
  | `nginx workers:` | The number of `exited on signal` lines in the error log, and the last one |

  The last line is `Result: no problem found` (exit status 0) or
  `Result: N problem(s) found` (exit status 4). Each `curl` call stops after
  10 seconds. A missing `curl`, `nginx`, `ss` or `getent` gives a `NOTE` for
  that check.

  Behind a front, many users share a few front addresses. Five users with the
  same browser who open the same `http://` address, or the same path without
  its last slash (`/dev`), within 10 seconds look like a loop in the access
  log. The check through the front under `Host names:` tells which it is.

- **On a Windows PC:** [scripts/client-check.ps1](scripts/client-check.ps1)
  shows, for each host name, the addresses that the PC resolves, the normal
  path (through the front), the certificate as a browser on the PC checks it,
  the direct path to the App server (with `-AppServer`), the hand-over mode
  and a verdict: `OK`, `LOOP`, `FRONT problem`, `SERVER problem`,
  `UNREACHABLE` or `NOT CHECKED`. The reason of a `LOOP` gives the two
  remedies. The exit status is 0 when each verdict is `OK`, 4 when one is
  not, and 2 when the script refuses the options (it then prints `ERROR`
  lines). See [check 5 of the self-check](docs/RUNBOOK.md#5-your-computer-does-each-name-reach-the-app).
- **The `http://` addresses in setup B:** `diagnose` and `client-check.ps1`
  do not check how the front answers them. On a PC, run
  `curl.exe -sS -o NUL -D - http://HOST/PATH`. The answer must be a redirect
  to `https://` from the front (the `Server` header of the front), not the
  page.

### Behind a TLS front on port 80

Some fronts take the browsers' HTTPS themselves and connect to this server over
plain HTTP on port 80, such as a WAF (web application firewall) or F5. Port 80
normally redirects to HTTPS, so the front gets the redirect again and again, and
the browser shows `ERR_TOO_MANY_REDIRECTS`. For such a front, add the option
`http` to the routes it uses (with `strip`: `strip,http`), then run `apply`:

```
# HOST                          PATH        PORT   OPTION
stgiss.perodua.com.my           /dev/       8110   http
api.example.perodua.com.my      /dev/api/   8000   strip,http
```

A host name with an `http` route gets its own server block on port 80. There,
nginx forwards each `http` route as on 443: with the same headers (also
`X-Forwarded-Proto: https`, because the browser used HTTPS to the front), the
same `Secure` session cookie and the same limits. A route of that host name
without `http` still redirects to HTTPS, also one under a route with it (such as
`/dev/api/` under `/dev/`). Behind the front, such a route loops, so give `http`
to every route that the front sends to port 80. Every other path answers 404, as
on 443. Host names without an `http` route and port 443 do not change. `apply` marks these routes,
and `status` shows their answer on port 80. If the Let's Encrypt renewal timer
is installed, `apply` also updates the copy of `https.sh` that the timer runs:
an older copy refuses `http`, and then the renewal fails.

Know these risks before you use `http`:

- Port 80 serves these routes, without encryption, to anybody who can reach it.
  `https.sh` does not check the address of the caller. If only the front must
  connect, let only the front's addresses reach port 80 (a firewall or a cloud
  security group; if ufw is active, `apply` prints the command).
- The connection from the front to this server is not encrypted. Use `http`
  only on a network that you trust.
- A user who types `http://` and reaches this server directly is not
  redirected to HTTPS on these paths.
- The front must redirect `http://` to `https://` itself, or take HTTPS only.
  If it forwards the browsers' plain HTTP to port 80, this server cannot tell
  those requests from HTTPS ones and serves them without a redirect. The
  browser then keeps no `Secure` cookie, and the sign-in fails without an error
  message.
- The front must send the browser's host name (the `Host` header). The services
  see the front's address as the caller (`X-Forwarded-For`, `X-Real-IP`), not
  the browser's.

Do not use `http` when browsers connect to this server directly: then port 80
must redirect them to HTTPS.

### An API route

Add the option `api` to the route of an API, such as the
[ISS-Oracle API](#iss-oracle-api), then run `apply`:

```
api.example.perodua.com.my      /dev/api/   8000   strip,api
```

On such a route, on 443 and (with `http`) on port 80:

- PATH followed by `docs`, `redoc` or `openapi.json` (here `/dev/api/docs`,
  `/dev/api/redoc` and `/dev/api/openapi.json`) answers 404. A FastAPI service,
  such as the ISS-Oracle API, shows its documentation there, with every route,
  to callers without a key.
- Each caller address can send at most 10 requests a second, with bursts of
  20. Above that, nginx answers 429 (Too Many Requests) and does not forward
  the request. The limit is for all `api` routes of this server together, on
  443 and on port 80. Every request to the ISS-Oracle API, also one without a
  key, opens a database session and writes a row in the request log.
- Behind a front (a WAF or F5), nginx sees the front's address as the caller.
  The limit is then for each front node, not for each calling system.

The numbers are `API_RATE` (requests a second, such as `10r/s`) and
`API_BURST` at the top of `https.sh`. If you change them, also change them in
this section and in `https-routes.conf.example`. Routes without `api` do not
change. `apply` marks the `api` routes, and `status` shows
`API: docs closed, rate limited` on them. As with `http`, `apply` also updates
the copy of `https.sh` that the Let's Encrypt renewal timer runs: an older copy
refuses `api`.

### Timeouts, snippets and the RP route

nginx waits 720 seconds for an answer of a service. A line with the word
`timeout` in place of the path changes this for one host name, or with `*` for
all host names. The line of a host name wins:

```
# HOST                          PATH        SECONDS
*                               timeout     2520
```

These options of a route add settings before or in its block:

| Option | Effect |
| --- | --- |
| `snippet=NAME` | nginx reads `nginx-snippets/NAME.conf` of the kit immediately before the block of the route. `apply` installs the file in `/etc/nginx/snippets`. `perodua-dev-close` sends the pages below `/dev` to `/uat` and leaves the App API and the sign-in open |
| `rp` | The route of the [RP service](docs/rp-service.md): the path stays, and a request body is at most 64 KB. Each App route on this server then gets a rule for `uiux/api/oidc/end_session` without an access log, because that address holds a token. `rp` does not go with `strip` or `api` |

Do not put `snippet=perodua-dev-close` on a server without `/uat`: its `/dev`
pages then go to a path that does not exist.

### A change of the nginx file by hand

`apply` writes the complete nginx file. When a person added, changed or removed
lines of the installed file, and the new file is different, `apply` stops before
any change. It prints the lines that only the present file has and the lines that
only the new file has. It also stops when an installed snippet is not the file of
the kit.

1. Put the change into the table or into the snippet of the kit, and make no other
   change of the table.
2. Run `apply`. The new file is now equal to the present one.
3. Make the other changes of the table and run `apply` again.

`apply --discard-changes` drops the change by hand. A block that somebody removed
to close an address then opens again.

### Later

Each is `sudo bash https.sh COMMAND` from the `scripts` folder, except the check
from a PC; `--help` lists them all.

| To | Run |
|---|---|
| Renew the certificate before it expires | `csr` (it keeps the key), have the request signed, `install-cert FILE [CHAIN]`. nginx is reloaded and must serve the new certificate, or the previous one comes back. |
| Renew a certificate from Let's Encrypt | Nothing: `perodua-https-renew.timer` renews it when fewer than 30 days are left. After downloading a newer `scripts` folder, run `letsencrypt --renew` from it, which updates the copy of the script that the timer runs (`apply` from it also updates that copy). |
| Change to a new key | `csr --new-key`, have the request signed, `install-cert FILE [CHAIN]` (or `letsencrypt`). nginx keeps the old key until then. |
| Change a path, a port or a timeout | Edit the table, then `apply`. |
| Add a host name | Add it to the table, `csr`, have the request signed, `install-cert FILE [CHAIN]`, then `apply`. With Let's Encrypt: add it to the table, `letsencrypt` (it prints the new record), have the record created, `letsencrypt` again, then `apply`. |
| Go back from Let's Encrypt to the issuer | `csr`, have the request signed, `install-cert FILE [CHAIN]`. The timer leaves that certificate alone. |
| Remove HTTPS | `uninstall --confirm yes`, which also removes the Let's Encrypt timer. With `--purge` it also deletes the key, certificate, request and table, and the Let's Encrypt accounts and certificates. |
| A page says it redirected you too many times | `diagnose`; with a WAF or another front proxy, `diagnose --front ADDRESS[:PORT]` (an address that the PCs resolve for the host name). A `PROBLEM` line about a redirect loop means that the front sends HTTPS requests to port 80, and port 80 redirects them. For a route without `http`, ask the front's owner to send HTTPS to port 443 with the original Host header (setup A), or add `http` to the route and run `apply` (setup B, with its risks). If the route already has `http`, run `apply`, or remove the other nginx file that serves the name (see the HTTP line of the route in `diagnose`). Do not send the front to the App port. See [Behind a WAF or another front proxy](#behind-a-waf-or-another-front-proxy) and the [record of 2026-10-08](docs/WAF-REDIRECT-LOOP-2026-10-08.md). |
| Check which path each name takes from a PC | On a Windows PC, in PowerShell, in the folder of [scripts/client-check.ps1](scripts/client-check.ps1): `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`, then `.\client-check.ps1 -AppServer APP_SERVER_IP`. It compares the normal path with the direct path to the App server and gives a verdict for each host name. See [check 5 of the self-check](docs/RUNBOOK.md#5-your-computer-does-each-name-reach-the-app). |

[Self-check](docs/RUNBOOK.md) · [Reference](docs/DEPLOYMENT.md) · [Tests](tests/README.md)
