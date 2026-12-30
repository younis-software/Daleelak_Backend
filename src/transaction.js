export async function inTransaction(database, callback) {
    const connection = await database.getConnection();
    let started = false;
    try {
        await connection.beginTransaction();
        started = true;
        const result = await callback(connection);
        await connection.commit();
        started = false;
        return result;
    } catch (error) {
        if (started) {
            try {
                await connection.rollback();
            } catch (rollbackError) {
                throw new AggregateError([error, rollbackError], 'Owner application transaction and rollback failed.');
            }
        }
        throw error;
    } finally {
        connection.release();
    }
}
