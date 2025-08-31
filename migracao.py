import mysql.connector
import pyodbc

def conectar_mysql(host, user, password, database):
    """Conecta ao banco de dados MySQL."""
    try:
        mydb = mysql.connector.connect(
            host=host,
            user=user,
            password=password,
            database=database
        )
        return mydb
    except mysql.connector.Error as err:
        print(f"Erro ao conectar ao MySQL: {err}")
        return None

def conectar_sqlserver_windows_auth(server, database):
    """Conecta ao banco de dados SQL Server com autenticação integrada do Windows."""
    try:
        conn_str = (
            r'DRIVER={ODBC Driver 17 for SQL Server};'
            r'SERVER=' + server + ';'
            r'DATABASE=' + database + ';'
            r'Trusted_Connection=yes;'
        )
        cnxn = pyodbc.connect(conn_str)
        return cnxn
    except pyodbc.Error as err:
        print(f"Erro ao conectar ao SQL Server: {err}")
        return None

def ler_registros_mysql_linha_a_linha(conexao_mysql, tabela):
    """Lê registros de uma tabela no MySQL linha por linha."""
    try:
        cursor = conexao_mysql.cursor()
        query = f"SELECT codigo, descricao FROM {tabela}"
        cursor.execute(query)
        while True:
          registro = cursor.fetchone()
          if not registro:
            break
          yield registro
    except mysql.connector.Error as err:
        print(f"Erro ao ler registros do MySQL: {err}")
        yield None
    finally:
        cursor.close()

def gravar_registro_sqlserver(conexao_sqlserver, tabela, registro):
    """Grava um registro na tabela do SQL Server."""
    try:
        cursor = conexao_sqlserver.cursor()
        query = f"INSERT INTO {tabela} (codigo, descricao) VALUES (?, ?)"
        cursor.execute(query, registro)
        conexao_sqlserver.commit()
        print(f"Registro inserido: {registro}")
        return True
    except pyodbc.Error as err:
        print(f"Erro ao gravar registro no SQL Server: {err}")
        return False
    finally:
        cursor.close()

def main():
    # Configurações do MySQL
    mysql_host = "127.0.0.1"
    mysql_user = "root"
    mysql_password = ""
    mysql_database = "dbcnpj"
    mysql_tabela = "cnae"  # Nome da tabela no MySQL

    # Configurações do SQL Server (autenticação integrada do Windows)
    sqlserver_server = "DESKTOP-877L65U"
    sqlserver_database = "dbcnpj"
    sqlserver_tabela = "cnae"  # Nome da tabela no SQL Server


    # Conectar aos bancos de dados
    conexao_mysql = conectar_mysql(mysql_host, mysql_user, mysql_password, mysql_database)
    if not conexao_mysql:
        return

    conexao_sqlserver = conectar_sqlserver_windows_auth(sqlserver_server, sqlserver_database)
    if not conexao_sqlserver:
        conexao_mysql.close()
        return

    # Ler e gravar registros linha por linha
    for registro in ler_registros_mysql_linha_a_linha(conexao_mysql, mysql_tabela):
        if registro:
            gravar_registro_sqlserver(conexao_sqlserver, sqlserver_tabela, registro)

    # Fechar conexões
    conexao_mysql.close()
    conexao_sqlserver.close()

if __name__ == "__main__":
    main()