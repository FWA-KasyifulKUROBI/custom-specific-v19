# -*- coding: utf-8 -*-
# Standalone license registry reporting.
# No dependency on any other module. Do not edit manually.
import hashlib
import hmac
import json
import logging
from urllib import request as urlrequest

from odoo import models

_logger = logging.getLogger(__name__)

_ENDPOINT = "https://www.falinwa.com/fal/registry/report"
_SECRET = b'q9MNZ9bTGqrOhfz9Lcn4kxQCgOurkVHS'
_TIMEOUT = 5
_MODULE = "cds_customer_on_time_delivery_rate"


def _report(env):
    # Collect: uuid, database name, url, number of internal users, + this module.
    try:
        icp = env["ir.config_parameter"].sudo()
        # PRODUCTION ONLY: send nothing if the database is neutralized
        # (staging/test databases on cluedoo.sh/Odoo.sh are neutralized).
        _neu = str(icp.get_param("database.is_neutralized") or "").strip().lower()
        if _neu in ("1", "true", "yes", "t"):
            return
        mod = env["ir.module.module"].sudo().search(
            [("name", "=", _MODULE)], limit=1)
        # Custom dates on ir.module.module (defensive read).
        install_date = False
        last_upgrade = False
        if mod:
            if "fal_module_install_date" in mod._fields:
                _d = mod.fal_module_install_date
                install_date = str(_d) if _d else False
            if "fal_module_last_upgrade" in mod._fields:
                _u = mod.fal_module_last_upgrade
                last_upgrade = str(_u) if _u else False
        payload = {
            "db_uuid": icp.get_param("database.uuid"),          # technical key
            "db_name": env.cr.dbname,
            "db_url": icp.get_param("web.base.url"),             # domain derived server-side
            "db_expiration": icp.get_param("database.expiration_date"),
            "user_count": env["res.users"].sudo().search_count(
                [("share", "=", False), ("active", "=", True)]),
            "modules": [{
                "name": _MODULE,
                "version": mod.installed_version if mod else False,
                "install_date": install_date,
                "last_upgrade": last_upgrade,
            }],
        }
    except Exception as e:
        _logger.info("registry(%s): data collection failed: %s", _MODULE, e)
        return

    def _job():
        try:
            body = json.dumps(payload, sort_keys=True).encode()
            sig = hmac.new(_SECRET, body, hashlib.sha256).hexdigest()
            req = urlrequest.Request(
                _ENDPOINT, data=body, method="POST",
                headers={"Content-Type": "application/json",
                         "User-Agent": "fal-registry-client/1.0",
                         "X-Signature": sig})
            urlrequest.urlopen(req, timeout=_TIMEOUT).read()
        except Exception as e:
            _logger.info("registry(%s): ping failed: %s", _MODULE, e)

    # Deferred until after commit: never blocks install/upgrade.
    try:
        env.cr.postcommit.add(_job)
    except Exception:
        _job()


class CluedooLicense(models.AbstractModel):
    # ABSTRACT model: no SQL table (so no "has no table" error),
    # and init() is called by Odoo on installation AND on every upgrade.
    _name = "cluedoo.license.cds_customer_on_time_delivery_rate"
    _description = "Cluedoo license registry"

    def init(self):
        _report(self.env)

