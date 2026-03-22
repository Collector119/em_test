from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession
class Database:
    def __init__(self, engine):
        self.engine = engine
        self.AsyncSessionCustom = async_sessionmaker(bind=self.engine,
                                                       class_=AsyncSession,
                                                       expire_on_commit=False,
                                                       autoflush=False
                                                       )

    async def execute(self, query):
        async with self.AsyncSessionCustom() as session:
            try:
                result = await session.execute(query)
                await session.commit()
            except Exception as e:
                print(e)
                await session.rollback()
                return None
        return result

    async def conn_close(self):
        await self.engine.dispose()