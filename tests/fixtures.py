from __future__ import annotations

SAMPLE_DATA = {
    "apiVersion": "1.5.0",
    "getMyAuth": {
        "clientId": "00000000-0000-4000-8000-000000000001",
        "authenticated": False,
        "apiIdent": "",
        "hash": "",
        "authError": "MissingApiIdentOrHash",
    },
    "getCanteens": [
        {
            "id": "10000000-0000-4000-8000-000000000001",
            "name": "Mensa am Adenauerring",
            "lines": [
                {
                    "id": "20000000-0000-4000-8000-000000000001",
                    "name": "Linie 1",
                    "meals": [
                        {
                            "id": "30000000-0000-4000-8000-000000000001",
                            "name": "Testgericht",
                            "mealType": "VEGAN",
                            "ratings": {
                                "averageRating": 4.5,
                                "ratingsCount": 2,
                                "personalRating": None,
                            },
                            "price": {"student": 300, "employee": 400, "guest": 500, "pupil": 350},
                            "statistics": {
                                "lastServed": "2026-06-01",
                                "nextServed": None,
                                "frequency": 3,
                                "new": False,
                            },
                            "allergens": ["WE"],
                            "additives": ["COLORANT"],
                            "images": [
                                {
                                    "id": "40000000-0000-4000-8000-000000000001",
                                    "url": "https://example.test/image.jpg",
                                    "rank": 0.5,
                                    "upvotes": 1,
                                    "downvotes": 0,
                                    "personalUpvote": False,
                                    "personalDownvote": False,
                                }
                            ],
                            "sides": [
                                {
                                    "id": "50000000-0000-4000-8000-000000000001",
                                    "name": "Salat",
                                    "mealType": "VEGAN",
                                    "price": {
                                        "student": 0,
                                        "employee": 0,
                                        "guest": 0,
                                        "pupil": 0,
                                    },
                                    "allergens": ["WE"],
                                    "additives": [],
                                    "environmentInfo": None,
                                    "nutritionData": None,
                                }
                            ],
                            "line": {
                                "id": "20000000-0000-4000-8000-000000000001",
                                "name": "Linie 1",
                                "canteen": {
                                    "id": "10000000-0000-4000-8000-000000000001",
                                    "name": "Mensa am Adenauerring",
                                },
                            },
                            "environmentInfo": {
                                "averageRating": 3,
                                "co2Rating": 3,
                                "co2Value": 100,
                                "waterRating": 2,
                                "waterValue": 200,
                                "animalWelfareRating": 3,
                                "rainforestRating": 3,
                                "maxRating": 3,
                            },
                            "nutritionData": {
                                "energy": 500,
                                "protein": 20,
                                "carbohydrates": 60,
                                "sugar": 5,
                                "fat": 10,
                                "saturatedFat": 2,
                                "salt": 1,
                            },
                        }
                    ],
                }
            ],
        }
    ],
}
