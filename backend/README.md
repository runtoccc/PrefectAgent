# PerfectAgent Backend

## 安装

1. 创建并激活 conda 环境：

```bash
conda create -n perfect-agent python=3.11 -y
conda activate perfect-agent
```

2. 安装依赖：

```bash
pip install -r requirement.txt
```

3. 准备环境变量：

```bash
cp .env.example .env
```

4. 启动 PostgreSQL：

```bash
docker run -d \
  --name perfect_agent_db \
  -p 127.0.0.1:5432:5432 \
  -e POSTGRES_USER=guianpeng \
  -e POSTGRES_PASSWORD=123456 \
  -e POSTGRES_DB=perfect_agent \
  postgres:latest
```

5. 执行数据库迁移：

```bash
alembic upgrade head
```

6. 启动 Neo4j 并导入图谱数据：

```bash
docker rm -f neo4j-ifish

docker create \
  --name neo4j-ifish \
  -p 7474:7474 \
  -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/123456 \
  -e NEO4J_dbms_security_auth__minimum__password__length=6 \
  neo4j:latest

docker run --rm --volumes-from neo4j-ifish alpine mkdir -p /data/dumps

docker cp /home/pengga/PerfectAgent/backend/data/ifishagent-kg.dump neo4j-ifish:/data/dumps/neo4j.dump

docker run --rm \
  --user=7474:7474 \
  --volumes-from neo4j-ifish \
  neo4j:latest \
  neo4j-admin database load --from-path=/data/dumps --overwrite-destination=true neo4j

docker start neo4j-ifish
```

## 启动

1. 如 PostgreSQL 容器未运行，先启动：

```bash
docker start perfect_agent_db
```

2. 如 Neo4j 容器未运行，先启动：

```bash
docker start neo4j-ifish
```

3. 启动后端服务：

```bash
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```
