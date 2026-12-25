import mysql.connector

import config


def get_db():
    return mysql.connector.connect(**config.db_connect_args())
