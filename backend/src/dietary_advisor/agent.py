from temporalio import activity

@activity.defn
async def check_dietary_safety(items: list[str], restrictions: list[str]) -> dict:
    """Check menu items against dietary restrictions.
    
    Args:
        items: Menu item names to check
        restrictions: Dietary restrictions (e.g. 'nut allergy', 'gluten-free', 'vegetarian')
    """
    # Mock safety data
    ALLERGENS = {
        'Margherita Pizza': ['gluten', 'dairy'],
        'Pepperoni Pizza': ['gluten', 'dairy', 'pork'],
        'Caesar Salad': ['dairy', 'gluten', 'anchovy'],
        'Sparkling Water': [],
        'Tiramisu': ['gluten', 'dairy', 'eggs', 'caffeine'],
    }
    
    results = []
    for item in items:
        allergens = ALLERGENS.get(item, [])
        conflicts = [r for r in restrictions if any(a in r.lower() for a in allergens)]
        results.append({
            'item': item,
            'safe': len(conflicts) == 0,
            'allergens': allergens,
            'conflicts': conflicts,
            'warning': f'⚠️ {item} contains: {", ".join(allergens)}' if conflicts else f'✅ {item} is safe',
        })
    
    all_safe = all(r['safe'] for r in results)
    return {
        'all_safe': all_safe,
        'results': results,
        'summary': '✅ All items are safe!' if all_safe else '⚠️ Some items have conflicts — see details',
    }
