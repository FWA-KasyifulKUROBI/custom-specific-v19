#import xml.etree.ElementTree as ET
from odoo import fields, models
from odoo.exceptions import UserError
import pytz
import json
import datetime
from time import localtime
from bs4 import BeautifulSoup
import logging
_logger = logging.getLogger(__name__)

MAX_RETRY = 5

class InheritCdpConnectorBaseRracks(models.Model):
    _inherit = "cds.connector.base"

    integration = fields.Selection(
        selection_add=[
            ("rracks_fetch_cnal", "Fetch data : CNAL"),
            ("rracks_fetch_boc", "Fetch data : BOC"),
            ],
        )

    def run(self, *args, **kwargs):
        self.ensure_one()
        res = super(InheritCdpConnectorBaseRracks, self).run(*args, **kwargs)
        integration = self.integration
        match integration:
            case "rracks_fetch_cnal":
                self.rracks_fetch_cnal()
                return res
            case "rracks_fetch_boc":
                self.rracks_fetch_boc()
                return res
        return res

    def rracks_fetch_cnal(self, i=0):
        self.ensure_one()
        if i == MAX_RETRY:
            raise UserError(f"Fetch fails to get new data after 5 retries . ")
        base_rracks = self.env.ref("cds_connector_base.rracks_fetch_cnal")
        model_data_f = self.env["cdp.connector.rracks.data.fetch"]

        full_data = base_rracks.base_send_request(method="GET")
        data = full_data.get("data")

        _10 = data.get("10")#佛山A00

        ### More spagetti code , so that we only have to do one .search() . 
        data_timestamp_datetime =   list(map(lambda x: {
                                        "timestamp" :   x,
                                        "date" :    datetime.datetime.fromtimestamp(int(x), pytz.timezone("Asia/Shanghai")).date(),
                                    }, list(_10.keys())))
        all_timestamps =            list(map(lambda x: x.get("date"), data_timestamp_datetime))
        found_data_f =              model_data_f.search([("date","in",all_timestamps), ("type", "=", "cnal")], order="id desc")
        found_datetime =            list(map(lambda x: x["date"], found_data_f))
        notfound_timestamps =       list(filter(lambda x: x["date"] not in found_datetime, data_timestamp_datetime))
        notfound_data =             [[_10[x["timestamp"]], x["date"]] for x in notfound_timestamps]

        new_data = model_data_f
        if len(notfound_data) == 0:
            self._retry_job(i)
        else:
            for data_with_datetime in notfound_data:
                new_data += model_data_f.create({
                    "type" :            "cnal",
                    "date" :            data_with_datetime[1],
                    "full_data" :       json.dumps(data_with_datetime[0]),
                    "data" :            str(data_with_datetime[0].get("average")),
                    })
        return new_data

    def rracks_fetch_boc(self, i=0):
        self.ensure_one()
        if i == MAX_RETRY:
            raise UserError(f"Fetch fails to get new data after {MAX_RETRY} retries.")
        model_data_f = self.env["cdp.connector.rracks.data.fetch"]

        base_rracks = self.env.ref("cds_connector_base.rracks_fetch_boc")
        html_data = base_rracks.base_send_request(method="GET")

        soup = BeautifulSoup(html_data, "html.parser")
        table = soup.find("table", attrs={"bgcolor": "#EAEAEA"})
        if not table:
            self._retry_job(i)
            return model_data_f

        result = []
        headers = []
        all_row = table.find_all("tr")
        for idx, row in enumerate(all_row):
            cols = [col.text.strip() for col in row.find_all("td")]
            if idx == 0:
                headers = [h.text.strip() for h in row.find_all(["th", "td"])]
                result.append(headers)
            if cols and "USD" in cols[0]:
                usd_row = cols
                result.append(cols)
                break
        #usd_raw = dict(zip(headers, usd_row))  # if need to be dict

        if not usd_row:
            self._retry_job(i)
            return model_data_f

        date_obj = datetime.datetime.strptime(usd_row[-1], "%Y/%m/%d %H:%M:%S").date()

        existing_data = model_data_f.search([("type", "=", "boc"), ("date", "=", date_obj)], limit=1)
        if existing_data:
            self._retry_job(i)
            return existing_data

        new_data_fetch = model_data_f.create({
            "type": "boc",
            "date": date_obj,
            "full_data": json.dumps(result),
            "data": str(usd_row[1]) if usd_row[1] else False,
        })
        return new_data_fetch

    def _retry_job(self, i):
        self.ensure_one()
        match self.integration:
            case "rracks_fetch_cnal":
                self.with_delay(
                    identity_key=f"rracks_fetch_cnal",
                    description=f"Fetch data CNAL (retry {i}/{MAX_RETRY})",
                    priority=10,
                    eta=datetime.datetime.now() + datetime.timedelta(minutes=15),
                ).rracks_fetch_cnal(i=i+1)
            case "rracks_fetch_boc":
                self.with_delay(
                    identity_key=f"rracks_fetch_boc",
                    description=f"Fetch data BOC (retry {i}/{MAX_RETRY})",
                    priority=10,
                    eta=datetime.datetime.now() + datetime.timedelta(minutes=15),
                ).rracks_fetch_boc(i=i+1)
