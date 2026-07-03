#!/usr/bin/env python
# -*- coding: utf-8 -*-


import sqlite3
import json
import time


class DataBase(object):
    def __init__(self):
        self.conn = sqlite3.connect("data.db")
        self.cursor = self.conn.cursor()
        self.create_user_post_table()
        self.create_user_like_table()
        self.create_mix_table()
        self.create_music_table()

    def _filter_ids_by_time(self, rows, start_time: str = "", end_time: str = ""):
        if end_time == "now":
            end_time = time.strftime("%Y-%m-%d")
        start_time = start_time or "1970-01-01"
        end_time = end_time or "2099-12-31"

        ids = set()
        for aweme_id, rawdata in rows:
            try:
                data = json.loads(rawdata)
                create_time = time.strftime(
                    "%Y-%m-%d", time.localtime(int(data.get("create_time", 0)))
                )
            except Exception:
                create_time = start_time
            if start_time <= create_time <= end_time:
                ids.add(str(aweme_id))
        return ids

    def create_user_post_table(self):
        sql = """CREATE TABLE if not exists t_user_post (
                        id integer primary key autoincrement,
                        sec_uid varchar(200),
                        aweme_id integer unique, 
                        rawdata json
                    );"""

        try:
            self.cursor.execute(sql)
            self.conn.commit()
        except Exception as e:
            pass

    def get_user_post(self, sec_uid: str, aweme_id: int):
        sql = """select id, sec_uid, aweme_id, rawdata from t_user_post where sec_uid=? and aweme_id=?;"""

        try:
            self.cursor.execute(sql, (sec_uid, aweme_id))
            self.conn.commit()
            res = self.cursor.fetchone()
            return res
        except Exception as e:
            pass

    def list_user_post_ids(
        self, sec_uid: str, start_time: str = "", end_time: str = ""
    ):
        sql = """select aweme_id, rawdata from t_user_post where sec_uid=?;"""

        try:
            self.cursor.execute(sql, (sec_uid,))
            return self._filter_ids_by_time(
                self.cursor.fetchall(), start_time, end_time
            )
        except Exception as e:
            return set()

    def insert_user_post(self, sec_uid: str, aweme_id: int, data: dict):
        insertsql = (
            """insert into t_user_post (sec_uid, aweme_id, rawdata) values(?,?,?);"""
        )

        try:
            self.cursor.execute(insertsql, (sec_uid, aweme_id, json.dumps(data)))
            self.conn.commit()
        except Exception as e:
            pass

    def create_user_like_table(self):
        sql = """CREATE TABLE if not exists t_user_like (
                        id integer primary key autoincrement,
                        sec_uid varchar(200),
                        aweme_id integer unique,
                        rawdata json
                    );"""

        try:
            self.cursor.execute(sql)
            self.conn.commit()
        except Exception as e:
            pass

    def get_user_like(self, sec_uid: str, aweme_id: int):
        sql = """select id, sec_uid, aweme_id, rawdata from t_user_like where sec_uid=? and aweme_id=?;"""

        try:
            self.cursor.execute(sql, (sec_uid, aweme_id))
            self.conn.commit()
            res = self.cursor.fetchone()
            return res
        except Exception as e:
            pass

    def list_user_like_ids(
        self, sec_uid: str, start_time: str = "", end_time: str = ""
    ):
        sql = """select aweme_id, rawdata from t_user_like where sec_uid=?;"""

        try:
            self.cursor.execute(sql, (sec_uid,))
            return self._filter_ids_by_time(
                self.cursor.fetchall(), start_time, end_time
            )
        except Exception as e:
            return set()

    def insert_user_like(self, sec_uid: str, aweme_id: int, data: dict):
        insertsql = (
            """insert into t_user_like (sec_uid, aweme_id, rawdata) values(?,?,?);"""
        )

        try:
            self.cursor.execute(insertsql, (sec_uid, aweme_id, json.dumps(data)))
            self.conn.commit()
        except Exception as e:
            pass

    def create_mix_table(self):
        sql = """CREATE TABLE if not exists t_mix (
                        id integer primary key autoincrement,
                        sec_uid varchar(200),
                        mix_id varchar(200),
                        aweme_id integer,
                        rawdata json
                    );"""

        try:
            self.cursor.execute(sql)
            self.conn.commit()
        except Exception as e:
            pass

    def get_mix(self, sec_uid: str, mix_id: str, aweme_id: int):
        sql = """select id, sec_uid, mix_id, aweme_id, rawdata from t_mix where sec_uid=? and  mix_id=? and aweme_id=?;"""

        try:
            self.cursor.execute(sql, (sec_uid, mix_id, aweme_id))
            self.conn.commit()
            res = self.cursor.fetchone()
            return res
        except Exception as e:
            pass

    def insert_mix(self, sec_uid: str, mix_id: str, aweme_id: int, data: dict):
        insertsql = """insert into t_mix (sec_uid, mix_id, aweme_id, rawdata) values(?,?,?,?);"""

        try:
            self.cursor.execute(
                insertsql, (sec_uid, mix_id, aweme_id, json.dumps(data))
            )
            self.conn.commit()
        except Exception as e:
            pass

    def create_music_table(self):
        sql = """CREATE TABLE if not exists t_music (
                        id integer primary key autoincrement,
                        music_id varchar(200),
                        aweme_id integer unique,
                        rawdata json
                    );"""

        try:
            self.cursor.execute(sql)
            self.conn.commit()
        except Exception as e:
            pass

    def get_music(self, music_id: str, aweme_id: int):
        sql = """select id, music_id, aweme_id, rawdata from t_music where music_id=? and aweme_id=?;"""

        try:
            self.cursor.execute(sql, (music_id, aweme_id))
            self.conn.commit()
            res = self.cursor.fetchone()
            return res
        except Exception as e:
            pass

    def insert_music(self, music_id: str, aweme_id: int, data: dict):
        insertsql = (
            """insert into t_music (music_id, aweme_id, rawdata) values(?,?,?);"""
        )

        try:
            self.cursor.execute(insertsql, (music_id, aweme_id, json.dumps(data)))
            self.conn.commit()
        except Exception as e:
            pass


if __name__ == "__main__":
    pass
