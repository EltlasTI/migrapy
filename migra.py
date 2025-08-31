import datetime
import pyodbc
from sqlalchemy import create_engine, text, exc, types, Table, Column, MetaData, Identity
import pandas as pd
import mysql.connector
import os
import logging

#CONFIGURACAO
MYSQL_HOST = os.environ.get("MYSQL_HOST") or "127.0.0.1"
MYSQL_USER = os.environ.get("MYSQL_USER") or "root"
MYSQL_PASSWORD = os.environ.get("MYSQL_PASSWORD") or "123"  
MYSQL_PORT = os.environ.get("MYSQL_PORT") or "3306"
MYSQL_DATABASE = os.environ.get("MYSQL_DATABASE") or "agenda"

SQL_SERVER_SERVER = os.environ.get("SQL_SERVER_SERVER") or "STI-138745\\SQLEXPRESS01"
SQL_SERVER_DATABASE = os.environ.get("SQL_SERVER_DATABASE") or "dbagenda"
SQL_SERVER_USER = os.environ.get("SQL_SERVER_USER")
SQL_SERVER_PASSWORD = os.environ.get("SQL_SERVER_PASSWORD") 

#CONFIGURACAO LOG
logging.basicConfig(filename='migracao.log', level=logging.DEBUG,
                    format='%(asctime)s - %(levelname)s - %(message)s', encoding='utf-8')

#CONEXOES
mysql_engine = None
engine_sql = None
cnx_mysql = None
cnx_sql = None


def normalize_column_name(name):
    #normaliza o nome da coluna removendo ou substituindo caracteres especiais
    return name.replace('İ', 'I')


def map_mysql_to_sqlserver_type(mysql_type):
    #mapeia tipos de dados MySQL para SQL Server
    mysql_type = mysql_type.lower()
    if "int" in mysql_type:
        return types.BIGINT  #definindo types.BIGINT explicitamente
    elif "varchar" in mysql_type or "char" in mysql_type:
        return types.String
    elif "date" in mysql_type:
        return types.Date
    elif "datetime" in mysql_type or "timestamp" in mysql_type:
        return types.DateTime
    elif "decimal" in mysql_type or "numeric" in mysql_type:
        return types.Numeric
    elif "float" in mysql_type or "double" in mysql_type:
        return types.Float
    elif "text" in mysql_type:
        return types.Text
    elif "tinyint(1)" in mysql_type:  #trata booleanos do MySQL
        return types.Boolean
    else:
        return types.String  #tipo padrão


def create_mysql_engine(host, database, user, password):
    #cria a engine SQLAlchemy para o MySQL
    try:
        conn_str = f'mysql+mysqlconnector://{user}:{password}@{host}/{database}?charset=utf8mb4'
        engine = create_engine(conn_str)
        logging.info("Engine SQLAlchemy para MySQL criada com sucesso.")
        return engine
    except Exception as e:
        logging.error(f"Erro ao criar engine SQLAlchemy para MySQL: {e}")
        return None


def create_sql_server_engine(server, database, user=None, password=None):
    #cria a engine SQLAlchemy para o SQL Server
    driver = 'ODBC Driver 17 for SQL Server'
    if user and password:
        conn_str = f'mssql+pyodbc://{user}:{password}@{server}/{database}?driver={driver}'
        logging.info("Conectando ao SQL Server com autenticação SQL Server.")
    else:
        conn_str = f'mssql+pyodbc://{server}/{database}?driver={driver}&Trusted_Connection=yes'
        logging.info("Conectando ao SQL Server com autenticação do Windows.")
    try:
        engine = create_engine(conn_str, fast_executemany=True)
        logging.info("Engine SQLAlchemy para SQL Server criada com sucesso.")
        return engine
    except Exception as e:
        logging.error(f"Erro ao criar engine SQLAlchemy para SQL Server: {e}")
        return None


def criar_tabela_sqlserver(engine_sql, table_name, columns, primary_key=None):
    #cria tabela no SQL Server usando SQLAlchemy e define a PK
    try:
        #cria metadados
        metadata = MetaData()

        #cria lista de colunas do SQLAlchemy
        sql_columns = []
        is_identity_column_found = False  #flag para identificar a coluna de identidade

        for i, col in enumerate(columns):
            col_name = normalize_column_name(col[0])
            data_type = col[1].lower()

            #define o tipo SQLAlchemy
            sql_type = map_mysql_to_sqlserver_type(data_type)

            #adiciona a coluna a lista
            column = Column(col_name, sql_type)

            #verifica se a coluna e chave primária e autoincremento
            if primary_key and len(primary_key) > 0 and col_name == primary_key[0]:
                try:
                    #tenta criar uma coluna de identidade (autoincremento) SOMENTE SE for um inteiro
                    if "int" in data_type:  #verificacao EXPLICITA do tipo no MySQL
                        column = Column(col_name, types.BIGINT, primary_key=True, autoincrement=True) #cria a coluna explicitamente como BIGINT

                        is_identity_column_found = True
                    else:
                        column.primary_key = True  #define como PK mesmo que não seja autoincremento
                    sql_columns.append(column)
                except Exception as e:
                    logging.warning(
                        f"Não foi possível definir a coluna {col_name} como autoincremento: {e}")
                    sql_columns.append(column)
            else:
                sql_columns.append(column)

        #cria tabela usando SQLAlchemy
        table = Table(table_name, metadata, *sql_columns)  #cria a tabela

        try:
            metadata.create_all(engine_sql)  #cria a tabela no banco
            logging.info(f"Tabela {table_name} criada com sucesso usando SQLAlchemy.")
            return is_identity_column_found

        except exc.SQLAlchemyError as e:
            logging.error(f"Erro ao criar tabela {table_name} com SQLAlchemy: {e}")
            return False

    except Exception as e:
        logging.error(f"Erro geral ao criar tabela {table_name}: {e}")
        return False


def transferir_dados(cnx_mysql, cnx_sql, table_name, columns, has_identity_column):
    #transfere registros do MySQL para o SQL Server usando cursores
    BATCH_SIZE = 1000  #define tamanho do buffer para insercao de registro
    try:
        with cnx_mysql.cursor() as cursor_mysql, cnx_sql.cursor() as cursor_sql:

            #monta sql INSERT
            column_names = [normalize_column_name(col[0]) for col in columns]
            placeholders = ', '.join(['?'] * len(column_names))
            insert_query = f"INSERT INTO [{table_name}] ({', '.join([f'[{col}]' for col in column_names])}) VALUES ({placeholders})"
            logging.debug(f"Query de inserção: {insert_query}")

            #executa a query SELECT no MySQL para carregar os dados
            cursor_mysql.execute(f"SELECT * FROM {table_name}")
            rows = cursor_mysql.fetchall()

            #converte os dados para o formato correto para insercao no SQL Server
            data = []
            for row in rows:
                #decodifica strings UTF-8 e converte datetime para string
                new_row = []
                for value in row:
                    if isinstance(value, bytes):
                        new_row.append(value.decode('utf-8'))
                    elif isinstance(value, datetime.datetime):
                        new_row.append(value.isoformat())  #converte datetime para string
                    elif value is None:
                        new_row.append(None)  #mante valores NULL
                    elif isinstance(value, bool):  #converte Booleanos
                        new_row.append(int(value))  #converte para 0 ou 1
                    else:
                        new_row.append(value)
                data.append(tuple(new_row))

            #define IDENTITY_INSERT ON (apenas se houver coluna de identidade)
            if has_identity_column:
                logging.info(f"Definindo IDENTITY_INSERT ON para a tabela {table_name}")
                cursor_sql.execute(f"SET IDENTITY_INSERT [{table_name}] ON")

            #insere os dados no SQL Server usando executemany
            try:
                for i in range(0, len(data), BATCH_SIZE):
                    batch = data[i:i + BATCH_SIZE]
                    cursor_sql.executemany(insert_query, batch)
                    cnx_sql.commit()
                    logging.info(f"Inseridos {len(batch)} registros na tabela {table_name}.")
                logging.info(f"Transferência de dados para tabela {table_name} concluída com sucesso.")
            except pyodbc.Error as e:
                logging.error(f"Erro ao inserir dados na tabela {table_name}: {e}")
                cnx_sql.rollback()  #rollback
                return False
            finally:
                #define IDENTITY_INSERT OFF (sempre)
                if has_identity_column:
                    logging.info(f"Definindo IDENTITY_INSERT OFF para a tabela {table_name}")
                    cursor_sql.execute(f"SET IDENTITY_INSERT [{table_name}] OFF")
            return True

    except Exception as e:
        logging.error(f"Erro geral na transferência de dados para {table_name}: {e}")
        if cnx_sql:
            cnx_sql.rollback()  #rollback
        return False


def drop_table_sqlserver(engine_sql, table_name):
    #exclui tabela no SQL Server usando SQLAlchemy ao executar script
    try:
        metadata = MetaData()
        table = Table(table_name, metadata, autoload_with=engine_sql)
        table.drop(engine_sql)
        logging.info(f"Tabela {table_name} excluída com sucesso do SQL Server.")
        return True
    except exc.NoSuchTableError:
        logging.warning(f"A tabela {table_name} não existe no SQL Server.")
        return True
    except Exception as e:
        logging.error(f"Erro ao excluir a tabela {table_name} do SQL Server: {e}")
        return False


def migrate_table(table_name):
    #Migra tabela do MySQL para o SQL Server
    logging.info(f"Iniciando migração da tabela: {table_name}")

    #exclui a tabela do SQL Server antes de recria-la
    if not drop_table_sqlserver(engine_sql, table_name):
        logging.error(f"Falha ao excluir a tabela {table_name}. Interrompendo migração da tabela.")
        return False

    #carrega informacoes sobre as colunas da tabela MySQL
    with cnx_mysql.cursor() as cursor_mysql:
        cursor_mysql.execute(f"DESCRIBE {table_name}")
        columns = cursor_mysql.fetchall()

    #carrega informacoes da PK do MySQL
    with cnx_mysql.cursor() as cursor_mysql:
        cursor_mysql.execute(f"SHOW INDEX FROM {table_name} WHERE Key_name = 'PRIMARY'")
        primary_key_info = cursor_mysql.fetchall()

    #Extrai o nomes da colunas PK
    primary_key_columns = [row[4] for row in primary_key_info] if primary_key_info else None

    has_identity_column = criar_tabela_sqlserver(engine_sql, table_name, columns, primary_key_columns)

    if has_identity_column is False:
        logging.warning(
            f"A tabela {table_name} não possui coluna de identidade (autoincremento). IDENTITY_INSERT será ignorado.")
    if has_identity_column is None:
        logging.error(f"Falha ao criar tabela {table_name}. Interrompendo migração da tabela.")
        return False

    #transfere dados
    if not transferir_dados(cnx_mysql, cnx_sql, table_name, columns, has_identity_column):
        logging.error(f"Falha ao transferir dados para tabela {table_name}. Interrompendo migração da tabela.")
        return False

    logging.info(f"Migração da tabela {table_name} concluída com sucesso.")
    return True


def main():
    #funcao main - chamadora
    global mysql_engine, engine_sql, cnx_mysql, cnx_sql

    try:
        #cria as engines e conexoes
        mysql_engine = create_mysql_engine(MYSQL_HOST, MYSQL_DATABASE, MYSQL_USER, MYSQL_PASSWORD)
        if mysql_engine is None:
            logging.error("Falha ao criar a engine do MySQL. Abortando.")
            exit()

        engine_sql = create_sql_server_engine(SQL_SERVER_SERVER, SQL_SERVER_DATABASE, SQL_SERVER_USER,
                                                 SQL_SERVER_PASSWORD)
        if engine_sql is None:
            logging.error("Falha ao criar a engine do SQL Server. Abortando.")
            exit()

        #conexao MySQL
        cnx_mysql = mysql.connector.connect(user=MYSQL_USER, password=MYSQL_PASSWORD,
                                             host=MYSQL_HOST, port=int(MYSQL_PORT), db=MYSQL_DATABASE,
                                             charset='utf8mb4')
        logging.info("Conexão MySQL estabelecida com sucesso.")

        #conexao pyodbc para o SQL Server
        sql_server_conn_str = f'DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={SQL_SERVER_SERVER};DATABASE={SQL_SERVER_DATABASE};Timeout=60;Pooling=No;Trusted_Connection=yes;'
        if SQL_SERVER_USER and SQL_SERVER_PASSWORD:
            sql_server_conn_str += f'UID={SQL_SERVER_USER};PWD={SQL_SERVER_PASSWORD};'
        else:
            sql_server_conn_str += 'Trusted_Connection=yes;'

        logging.debug(f"String de conexão ODBC: {sql_server_conn_str}")
        cnx_sql = pyodbc.connect(sql_server_conn_str)
        logging.info("Conexão pyodbc para SQL Server estabelecida com sucesso.")

        #carrega lista de tabelas do MySQL
        with cnx_mysql.cursor() as cursor_mysql:
            cursor_mysql.execute("SHOW TABLES")
            tables = [table[0] for table in cursor_mysql.fetchall()]

        #efetua loop em cada tabela e migra cada uma
        for table_name in tables:
            if not migrate_table(table_name):
                logging.error(f"A migração da tabela {table_name} falhou. Interrompendo o processo.")
                break  # Interrompe a migração se uma tabela falhar

    except Exception as e:
        logging.error(f"Erro geral durante a migração: {e}")

    finally:
        #finalizacao processo
        try:
            if cnx_mysql:
                cnx_mysql.close()
                logging.info("Conexão MySQL fechada.")
        except Exception as e:
            logging.error(f"Erro ao fechar conexão MySQL: {e}")

        try:
            if cnx_sql:
                cnx_sql.close()
                logging.info("Conexão SQL Server fechada.")
            else:
                logging.warning("Conexão SQL Server já estava fechada ou não foi criada.")
        except Exception as e:
            logging.error(f"Erro ao fechar conexão SQL Server: {e}")

        try:
            if mysql_engine:
                mysql_engine.dispose()
                logging.info("Engine MySQL descartada.")
            else:
                logging.warning("Engine MySQL já estava descartada ou não foi criada.")
        except Exception as e:
            logging.error(f"Erro ao descartar engine MySQL: {e}")

        try:
            if engine_sql:
                engine_sql.dispose()
                logging.info("Engine SQLAlchemy descartada.")
            else:
                logging.warning("Engine SQLAlchemy já estava descartada ou não foi criada.")
        except Exception as e:
            logging.error(f"Erro ao descartar engine SQLAlchemy: {e}")

        print("Migração concluída.")
        logging.info("Migração concluída.")

if __name__ == "__main__":
    main()    