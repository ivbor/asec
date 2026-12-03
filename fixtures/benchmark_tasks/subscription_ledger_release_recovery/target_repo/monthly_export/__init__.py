from invoicing import total_for
def row(state, customer, month): return {"customer":customer,"total":total_for(state,customer,month)}
